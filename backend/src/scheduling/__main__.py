"""Explicit database provisioning and read-only status; not a dashboard replacement."""
import argparse
import json
from .config import _local_process, cluster_options, load_local_cluster
from .database import Database
from .queue import CaseQueue


def main():
    from .cos_capacity import add_arguments

    parser = argparse.ArgumentParser(description='多实例调度管理（建表与故障排查；日常配置由 Web 启动自动同步）')
    parser.add_argument('--config', help='兼容旧版数据库 JSON 文件；使用此项时须指定 --scope')
    parser.add_argument('--scope', help='核对当前环境的 scope；本机旧版 --config 模式须显式指定')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('initialize', help='显式创建调度表，需要建表权限')
    settings = commands.add_parser('configure')
    settings.add_argument('--global-limit', type=int, required=True)
    settings.add_argument('--worker-limit', type=int, default=5)
    settings.add_argument('--paused', action='store_true')
    pool = commands.add_parser('pool')
    pool.add_argument('name')
    pool.add_argument('--limit', type=int, required=True)
    status = commands.add_parser('status')
    status.add_argument('run_id')
    history = commands.add_parser('restore-history', help='预览或导入单实例历史批次')
    history.add_argument('--apply', action='store_true', help='确认导入，省略时仅列出旧批次')
    history.add_argument('--batch', help='只处理一个旧批次，使用预览中显示的名称')
    history.add_argument('--source-prefix', default='code-review-benchmark/run-data',
                         help='旧 COS 运行前缀，默认为 ST 单实例前缀')
    audit = commands.add_parser('audit-storage', help='只读估算运行数据容量和可迁移空间')
    add_arguments(audit)
    args = parser.parse_args()
    try:
        if args.command == 'restore-history':
            return _restore_history(args)
        if args.command == 'audit-storage':
            return _audit_storage(args)
        queue = _queue(args)
    except ValueError as error:
        parser.error(str(error))
    if args.command == 'initialize':
        queue.database.initialize()
    elif args.command == 'configure':
        queue.configure(args.global_limit, args.worker_limit, paused=args.paused)
    elif args.command == 'pool':
        queue.configure_pool(args.name, args.limit)
    else:
        print(json.dumps(queue.tasks(args.run_id), ensure_ascii=False, indent=2, default=str))


def _restore_history(args):
    from botocore.exceptions import BotoCoreError, ClientError
    from pymysql import MySQLError
    from .history import migrate
    if args.config is not None:
        raise ValueError('恢复历史使用当前 Web 容器的配置')
    try:
        return migrate(scope=args.scope or 'st', apply=args.apply, batch=args.batch,
                       source_prefix=args.source_prefix)
    except (BotoCoreError, ClientError, MySQLError) as error:
        raise ValueError(f'读取 COS 或 MySQL 失败（{error}）') from None


def _audit_storage(args):
    from .cos_capacity import run

    if args.config is not None:
        raise ValueError('容量盘点使用当前 Web 容器的配置')
    try:
        return run(args)
    except RuntimeError as error:
        raise ValueError(str(error)) from None


def _queue(args):
    if args.config is not None and args.scope is None:
        raise ValueError('使用 --config 时须指定 --scope')
    if args.config is not None and _local_process():
        scope = args.scope
    else:
        load_local_cluster()
        scope = cluster_options().get('scope')
        if not scope:
            raise ValueError('请配置多实例环境的 BENCH_CLUSTER_SCOPE 或本机 cluster.local.json')
        if args.scope is not None and args.scope != scope:
            raise ValueError('--scope 与当前集群不一致，请检查 BENCH_CLUSTER_SCOPE 或本机 cluster.local.json')
    return CaseQueue(Database.from_config(args.config), scope)


if __name__ == '__main__':
    raise SystemExit(main())
