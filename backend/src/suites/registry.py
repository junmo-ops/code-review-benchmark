"""Suite registry and frozen identity validation. Never guess an unknown suite."""
from .aacr.adapter import AACRSuite
from .swe_prbench.adapter import SWEPRBenchSuite
from .swe_prbench_llm.adapter import SWELLMSuite
from .codefuse_cr.adapter import CodeFuseSuite
SUITES = {"codefuse_cr": CodeFuseSuite(), "aacr": AACRSuite(), "swe_prbench": SWEPRBenchSuite(), "swe_prbench_llm": SWELLMSuite()}

# Exact source revisions retained for batches created before partial scoring and
# provenance metadata were added. The current bytes are pinned too, so later
# scorer changes cannot silently become compatible with an old batch.
# The pipeline revision below only defers review-tool imports; grading logic
# and parameters are identical, so existing saved answers can still be scored.
# The 585 retry revision pins the delivered bytes and their LF/CRLF forms.
AACR_COMPATIBLE_REVISIONS = {
    "vendor/aacr/evaluation/pipeline.py": {
        "previous": {"9d9e3ec0cbf9eada45a0a0b8c8ddf97eb153bacdc116a18e08d6dcac3c0820cf"},
        "current": {"f774ab3d53dc9839defe4778f56d654a9058c3b7515a018ed7324ceca732242d"},
    },
    "backend/src/suites/aacr/adapter.py": {
        "previous": {"c93ca39a1d9880584d72c6a1cfbecae2d79b2df1e99108343db64928408df283"},
        "current": {
            "7e6ff6a3c25130c5c8c068902e0c1475bf8a2854778d7db74cfe2e348723b975",
            "44bbadea69a331b8a63ccadb0fff0aacab9b5e9ec3dc2e7d1fe2c3cafea43881",
        },
    },
    "backend/src/suites/aacr/evaluator.py": {
        "previous": {"881c95275bea4f9c860fb6d9a5d617cc1f1267392c935b7f92055798fed7a81b",
                     "72a75921d544b7ecbfd35db16c3650223b9838863adc7c9d8b79da056c76de0a",
                     "0c498a21f5c354af1b39c58fc6fe117968def8a471a51073c017350e1b0440ce",
                     "dfaf576d41fb5ace772eb8bdd22e7d77757da837e1c852046faeed988706f932"},
        "current": {"6fa21c888e446aa555398effa2ad33472df473c491f3d1716fc9e777aecdce9b",
                    "9ab605d2097f56bc577f5bd3eec5a4fb95574792753b4adeaf4e378c92ac8851",
                    "955e324f7000cf5961e09eae644de7db44d4c5e35a862ec2600e9979baae5488"},
    },
    "backend/src/suites/aacr/judge_transport.py": {
        "previous": {"82eddcbf39a10b4d2ba2f6b3345335e1eceaa46393136e8177b19f29513d0929",
                     "bc3f4d4e78e3c4d8e14d4b1c81c0a406f4d253be1d67e3e03bff3c694b85fcd2"},
        "current": {"e4832abe2fdab822c767af261a197f56bc0e6b6c92e543d163767253c4bae8fa",
                    "5336e33cbbc95808d141b66732d8be9b118721512a71d907fd984376294242df",
                    "6e389618bb2f0c0dab5284e86a736b6853e41d32be6bfa731f5db4c6150d5c25"},
    },
    "backend/src/suites/aacr/report.py": {
        "previous": {"f701e07ae5cd4f44dfcaed5da09e74816e83304502babf0ea860282bc81f0edb"},
        "current": {"fc729a96fc120bf1ff3bfed46b7ad463a2c01a617c107f4cd70895ca33c53c4b"},
    },
}

# Transport retries and request replay preserve the native matching/scoring
# parameters. Only these exact additions may accompany an approved migration.
AACR_SCORING_ADDITIONS = {
    'backend/src/suites/aacr/judge_transport.py': AACR_COMPATIBLE_REVISIONS['backend/src/suites/aacr/judge_transport.py']['current'],
    'backend/src/suites/aacr/evaluation_resume.py': {
        'f080fee006e8ab2bc379418e294bd0fd47803f2983492cfe7a0edb60b32de29f',
        '79643b0a030727a0e3bcbf5a972d8be5568675556484d3255a44f4cb554fc75b',
    },
}


def compatible_frozen_identity(frozen, current, suite_id):
    if frozen == current:
        return True
    if not _is_compatible_aacr_pair(frozen, current, suite_id):
        return False
    previous_files = frozen.get("files")
    current_files = current.get("files")
    if not _same_identity_metadata(frozen, current, previous_files, current_files):
        return False
    return _has_only_compatible_aacr_changes(previous_files, current_files)


def _is_compatible_aacr_pair(frozen, current, suite_id):
    return suite_id == "aacr" and isinstance(frozen, dict) and isinstance(current, dict)


def _same_identity_metadata(frozen, current, previous_files, current_files):
    if not isinstance(previous_files, dict) or not isinstance(current_files, dict):
        return False
    previous_meta = {key: value for key, value in frozen.items() if key != "files"}
    current_meta = {key: value for key, value in current.items() if key != "files"}
    additions = set(current_files) - set(previous_files)
    allowed = not additions or additions == set(AACR_SCORING_ADDITIONS)
    return previous_meta == current_meta and set(previous_files) <= set(current_files) and allowed


def _has_only_compatible_aacr_changes(previous_files, current_files):
    changed = False
    for name, current_hash in current_files.items():
        previous_hash = previous_files.get(name)
        if previous_hash == current_hash:
            continue
        path = name.replace('\\', '/')
        if previous_hash is None and current_hash in AACR_SCORING_ADDITIONS.get(path, ()):
            changed = True
            continue
        revisions = AACR_COMPATIBLE_REVISIONS.get(path)
        if not revisions or previous_hash not in revisions["previous"] or current_hash not in revisions["current"]:
            return False
        changed = True
    return changed

def get_suite(name):
    try:
        return SUITES[name]
    except KeyError:
        raise ValueError(f"案例集 {name!r} 尚未接入；已支持：{', '.join(SUITES)}。不能套用 AACR 评分。") from None

def ensure_compatible(suite, reviewer):
    missing = suite.required_capabilities - reviewer.CAPABILITIES
    if missing:
        raise ValueError("检视工具不支持该案例集所需能力：" + ", ".join(sorted(missing)))

# Review and Martian only need the unchanged AACR case loader.
# Project only these pinned C01 file revisions onto the pre-C01 manifest.
# The original evaluator must never use this compatibility path.
_PRE_C01_FILES = {
    'adapter.py': (
        '339b2ccc653ed8c65b0fa88f85a61f101d31f418212527a3c3ecd98fe8ffbff5',
        'ad8ae8c895b2163c855b39eaf1215b816f6817835c0b070e54b33138fb30d51e',
        '40803692228b655ff78c64a673bd7d3cda1eb13e803a19bdfaf180d661fe5922'),
    'evaluation_resume.py': (
        '79643b0a030727a0e3bcbf5a972d8be5568675556484d3255a44f4cb554fc75b',
        '081bf68d87a28ac468713bfcadb1d32f12b03721f3b9a459a0ac68ba1fba142f',
        'b4438e6770cc553e558181558df7460525774a519440afed0a8eb5ac2947f832'),
    'evaluator.py': (
        '955e324f7000cf5961e09eae644de7db44d4c5e35a862ec2600e9979baae5488',
        '093f340d2fe5207123ec96505931d5379370ac6a905e682f7c0ddc353dacf593',
        'c3037d38bd67d219c3be58ddd41236a6ff787b35e503fc631c04cd3556c37851'),
    'judge_transport.py': (
        '6e389618bb2f0c0dab5284e86a736b6853e41d32be6bfa731f5db4c6150d5c25',
        '9a09e75cb74f075ddace9b8ce125626a3808e44a8757f7a50ec119f6d6ea2f7d',
        'aa7cf8c4a115f4a0b8d7e73db2662a712fd029914e99133251875850e7606d4e'),
    'decision.py': (
        None,
        '19184a86bc866c727af0de9a6766a4a9a212fe22af746f6f632f194249afddde',
        'a9491d006e6b8e76f4e1fdc14905a79846eb72c4d1267321cdacd1e860108029'),
}


# Pinned alternative line endings of the four pre-C01 sources.
_PRE_C01_ALTERNATES = {
    'adapter.py': '5e4b764b71f1ec05befffc6502affee9fc5b43d555a33ae304bc5ec37439b767',
    'evaluation_resume.py': 'f080fee006e8ab2bc379418e294bd0fd47803f2983492cfe7a0edb60b32de29f',
    'evaluator.py': '9ab605d2097f56bc577f5bd3eec5a4fb95574792753b4adeaf4e378c92ac8851',
    'judge_transport.py': '5336e33cbbc95808d141b66732d8be9b118721512a71d907fd984376294242df',
}


def _legacy_aacr_identity(current, frozen):
    identity = dict(current)
    identity.pop('original_decision', None)
    files = dict(identity['files'])
    for filename, (previous, lf, crlf) in _PRE_C01_FILES.items():
        path = 'backend/src/suites/aacr/' + filename
        if path not in files:
            path = path.replace('/', '\\')
        if files.get(path) not in (lf, crlf):
            return current
        if previous is None:
            del files[path]
        else:
            alternative = _PRE_C01_ALTERNATES[filename]
            files[path] = alternative if frozen.get('files', {}).get(path) == alternative else previous
    return dict(identity, files=files)


def _valid_suite(config, suite, frozen, review_only):
    current = suite.identity()
    if compatible_frozen_identity(frozen, current, suite.id):
        return True
    if suite.id != 'aacr':
        return False
    from application.retry_compat import prior_transport
    previous = prior_transport(current['files'])
    if not previous:
        return False
    current = dict(current, files=previous)
    if compatible_frozen_identity(frozen, current, suite.id):
        return True
    if not review_only and config.get('evaluator', {}).get('id') != 'martian':
        return False
    return isinstance(frozen, dict) and compatible_frozen_identity(frozen, _legacy_aacr_identity(current, frozen), suite.id)


def resolve_run_suite(config, verify=True, *, review_only=False):
    frozen = config.get("suite")
    if frozen is None:
        if config.get("schema_version", 1) != 1:
            raise ValueError("新格式批次缺少案例集信息")
        # Existing batches in this engineering project used only the AACR adapter.
        return get_suite("aacr")
    suite = get_suite(frozen["id"])
    if verify and not _valid_suite(config, suite, frozen["identity"], review_only):
        raise ValueError("案例集适配器或评分器已变化；请恢复原版本或创建新批次")
    return suite
