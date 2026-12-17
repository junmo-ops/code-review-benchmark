"""Project only pinned transport changes onto the immediately preceding release.
Preserve all other hashes, including the judge decision protocol and DSH dependencies.
"""
_REVISIONS = {
    'backend/src/application/model_retry.py': {
        '7272bb1c90c87d9f99143630061a12e26e940e373a4c0f0440c19da7bd5bf8bb': None,
        '9d18282786c702e645065b6156c271855fbc081e5713928529483b573fe68505': None,
    },
    'backend/src/suites/aacr/adapter.py': {
        '0ff288128cf9e954900214b6c9c064f6a9ad9177506a78fa1ee1d13d228dd8d3': 'ad8ae8c895b2163c855b39eaf1215b816f6817835c0b070e54b33138fb30d51e',
        '4e3f2f03a7254000ece5231c5c2bb91c4ea973ef5a2373711d11d5d59f2e2885': '40803692228b655ff78c64a673bd7d3cda1eb13e803a19bdfaf180d661fe5922',
    },
    'backend/src/suites/aacr/evaluator.py': {
        'e7e83ef273304f149e22f2248a03ea7860bb4544eb00efc3686e03205dda66cd': '093f340d2fe5207123ec96505931d5379370ac6a905e682f7c0ddc353dacf593',
        '8594fa4d4f12a4745c240ab1218b61682e4508e504c460de21e218c31b4fa486': 'c3037d38bd67d219c3be58ddd41236a6ff787b35e503fc631c04cd3556c37851',
    },
    'backend/src/suites/aacr/judge_transport.py': {
        '836430b82ff457e136f44d0991c17ef4e27cd11c5d500c8fa215d30b334fd246': '9a09e75cb74f075ddace9b8ce125626a3808e44a8757f7a50ec119f6d6ea2f7d',
        'd6f5eb44b014e61c71394a7f1eb10798a637caf22aa74d87efe51c465a7a3d11': 'aa7cf8c4a115f4a0b8d7e73db2662a712fd029914e99133251875850e7606d4e',
    },
    'backend/src/reviewers/dsh_skill/adapter.py': {
        '4d862ae2e76fcb3ca439823324f1d8f9529b763a2eed18d87e04642ddb044709': '38aa93edd109e3d4463093da1db8e7e19c8bb903c0c8105c643dcc77a3cd9e4b',
        'f1bd4e45d06189140d2e33fbc51ff59faac97200ba0f5ce0b6ddeeae475c63b3': '9e6feeb681d02a9e18e3c2cd8ad1e6a20a8f6cbc82684fc22e96fb42b3920c1e',
    },
    'backend/src/reviewers/dsh_skill/gateway.py': {
        '55a59bac9c6a833fe90200285204c07e15b524db60cbbb8cae0f7f9fd4c78d9a': '02e75745ec27fb8feffe024dfe3c3a80cf0cf206a3bc43234637ec845a6cda5c',
        'afe13924cacad2ed5f79ba777d057adc7f3265c646301c1f9aa8f822e3b66d53': 'ba30f92f80137901dbfc8ee4aa8fdf12cce1c2c80188f2533a97e8a147d302d5',
    },
    'backend/src/reviewers/dsh_skill/runtime.py': {
        'fe95e2157cd6281140cdea2e423eb023d63e97842ace890400171f1671f5ac09': 'ff5ef07f166b408d9c0eb75738d1c75234c30b8ffac483f44777e4e6fe87c802',
        '6c8c7d10ecad8b0c2b6290d0f8cadb10c8142aafa6b9b1b29b01190e373b9775': 'eac21bfdf7fd05acddcd8af440a8aaed7daadf7bfc3dd4f52a7d319606b9474c',
    },
    'backend/src/reviewers/dsh_skill/reporting.py': {
        'f5de6df40214292fca1578b823de5f0aff5b8e5b24efb58472f7e6e0d9093dd5': 'de795de8b11a84f64603373e6c7f024d864dfc8133faaf415e137ff663e50735',
        '6ca050d6a2e7aaa67ad1d43039d3bb0915fe3e9b3c703710cf5695612f99103a': '32b58174d42eb1695b8459ab6936deace55f6a889d0120350c2ed2a10be6bc74',
        'c2926288347170532d57d875397488820fa40ea4ac2dfa514e2bf89206aaba61': '32b58174d42eb1695b8459ab6936deace55f6a889d0120350c2ed2a10be6bc74',
    },
}


def prior_transport(files):
    previous = {}
    found = False
    for path, digest in files.items():
        key = path.replace(chr(92), '/')
        if key in _REVISIONS:
            if digest not in _REVISIONS[key]:
                return None
            digest = _REVISIONS[key][digest]
            if digest is None:
                found = True
                continue
        previous[path] = digest
    return previous if found else None
