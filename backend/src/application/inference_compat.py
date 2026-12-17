"""Only accept the exact pre-inference runtime for existing unmodified batches.
Each source maps current SHA-256 to its ac6562c counterpart (LF and CRLF).
All other file hashes and runtime attributes must still match exactly.
"""
REVISIONS = {'backend/src/application/inference.py': {'91b9cb8afe1185e62b206f17300ca00593fa8aaa853fbb0179d30e304819390a': None,
                                          '9ce8f305d4fc30247c7656728559c02737e4d9d1f7e090c90fc95bcd581354eb': None},
 'backend/src/multiround/api.py': {'5d9c53709f82acc424b533dfa98e13e0c1ef875648570133302c00e576ebfca2': 'f589295cbd7a111c6d1490771fe291a5b32b8027e97651ced5d3d0f73b52d258',
                                   '8062e17ebacd7365a2d1d4ccc9f5e8981dc33ffbc5d389ab26eb144b5a572fcb': '5b9a0b129c3fbc0fe24aad9be844fb353609dd16e122f4f4bdf7f35a4d688531'},
 'backend/src/multiround/cli.py': {'9612ae2f18b10c61a28c26c43df32a30217ef6230a79ab46a4a5eabda3ca9e79': 'b507dd24a1e38465f7009d4a7acd75144c099c92472d57b99a5789e298a41154',
                                   'fa520500f4b4179117a2a0ae1c1abf98bdadc7da9972295bef4962310170ff89': '5a2267e13ee424e44cc8231ac5f46c0ad55058089ce99959febd971b31b6db4d'},
 'backend/src/multiround/core.py': {'4d2e3421b30d13175c6385fecaa9de72fd04c91ca26b28754215091689d9caeb': '57af91393047d17e6dc91508dbb1dd03ed70880f14480284a0b0c9e046e74735',
                                    'f6f25504c47fd2531b89cdca052e810e90b1c3513f0eb8ffaaa0da0c96f83844': 'bed3753ef962b9913913cba38eb6a5fe923d959f5274de5255a768823d6f1044'},
 'backend/src/reviewers/dsh_skill/adapter.py': {'38aa93edd109e3d4463093da1db8e7e19c8bb903c0c8105c643dcc77a3cd9e4b': 'fe4af2075eed5af9815d9da1dda9cf2d3bb566154ad38f299e418ec753504a73',
                                                '9e6feeb681d02a9e18e3c2cd8ad1e6a20a8f6cbc82684fc22e96fb42b3920c1e': '3ebc1496ad1f172dd86d104b8f9bd02320cb5834367c1f1da57840f49fa0a0f4'},
 'backend/src/reviewers/dsh_skill/gateway.py': {'02e75745ec27fb8feffe024dfe3c3a80cf0cf206a3bc43234637ec845a6cda5c': 'd879a374d5213741516cba246377a077f970a3318d5f6cd2c83ec7b4c007c844',
                                                'ba30f92f80137901dbfc8ee4aa8fdf12cce1c2c80188f2533a97e8a147d302d5': 'ce42a8e217e0141ea3c9d593201a0561e3f3dadc7062606b4a6c2bd03b4120de'},
 'backend/src/reviewers/dsh_skill/runtime.py': {'eac21bfdf7fd05acddcd8af440a8aaed7daadf7bfc3dd4f52a7d319606b9474c': 'af8b11529f642fd0b9a64dcaa76036e03d4810388281917f53c9264c1cecbb25',
                                                'ff5ef07f166b408d9c0eb75738d1c75234c30b8ffac483f44777e4e6fe87c802': '1ee5b6fe5d3bb63c2349ab16a4c3e47ffea050693a54953247b5d33c42bf3f5e'},
 'backend/src/runner/cloud.py': {'4c9d549baee4aa36e9dba5816ba7d860830f8c8aecc6906dc4b4c88e29a5b4d5': '54a95fbc6e70465b23bf159fd5a7fa35914ceeb8b5e4e623e419b4941466062e',
                                 'ddfe436be2056638da29413ff86f689c6816f27e2252ca6aa53c03c46aaaa3ab': '76561612d4ae4239582f6eec4b3730ed2317ca1c285ef18ba30c4b091943282e'},
 'backend/src/runner/evaluation.py': {'83174752b16e37d09604dc37e8573de7ee8d019a7cd600d32fc039a123a9bc67': '1c3d88fabb4d108f57755981aa72a09663eb0f434306a73a76f087cd3d3ac4ed',
                                      'c09ab075a8f82a54b65e560e8ecc1901dc17faec9cc3979f4d1d0907827c3d12': 'ec7e0951bde3739a8d9bceb4b4514b4c48739032dbdba961ac272b254ab3fe94'}}


def prior_files(files):
    previous = {}
    for path, digest in files.items():
        revisions = REVISIONS.get(path.replace(chr(92), '/'))
        if revisions:
            if digest not in revisions:
                return None
            digest = revisions[digest]
        if digest is not None:
            previous[path] = digest
    return previous


def prior_tool(current):
    files = prior_files(current.get('adapter_files', {}))
    if files and files != current['adapter_files']:
        return dict(current, adapter_files=files)
    return None


def previous_tools(current, *, pre_inference=True):
    from .retry_compat import prior_transport
    files = prior_transport(current.get('adapter_files', {}))
    if files:
        current = dict(current, adapter_files=files)
        yield current
    if pre_inference:
        previous = prior_tool(current)
        if previous:
            yield previous


def matches_tool(cfg, current):
    if current == cfg['tool_hashes']:
        return True
    if cfg.get('reviewer') != 'dsh_skill':
        return False
    return cfg['tool_hashes'] in previous_tools(current, pre_inference='review_parameters' not in cfg)

# Pre-log workbench release. Only the trace observer and CLI gate changed.
_LOG_CHANGES = {
    'backend/src/multiround/cli.py': {
        '2e59a8c2dad2a4b8d6f9885282517af488b9c2500c893040a0df223339074388': 'fa520500f4b4179117a2a0ae1c1abf98bdadc7da9972295bef4962310170ff89',
        'a410150d9c177c21126103ff5dda79c0c95dc0d31b2671e08a9bbf3907cdc2d7': '9612ae2f18b10c61a28c26c43df32a30217ef6230a79ab46a4a5eabda3ca9e79',
    },
    'backend/src/runner/model_trace.py': {
        '027b3d69eb211b900e41f79e45b62b85448579be099bfc82ccf21bed3060577e': 'bbd8527712fa0551fcf3dca6fa62ba0128a5327fca2cd424481eef5979aaa5ba',
        '2782e80dae845504ae89a0094b1e6834ffa4e514b863761ad8fa0a3ae026fa07': '2cf0081589a8df1b3a3eead4cc6d9879fbea4b8da32cbeba91b9c15e65b754d9',
    },
}


def matches_multiround(cfg, current):
    frozen = cfg['identity']
    if current == frozen:
        return True
    previous = {}
    for path, digest in current.items():
        changes = _LOG_CHANGES.get(path.replace(chr(92), '/'))
        if changes and digest not in changes:
            return False
        previous[path] = changes[digest] if changes else digest
    if previous == frozen:
        return True
    return bool(frozen) and 'review_parameters' not in cfg and prior_files(previous) == frozen
