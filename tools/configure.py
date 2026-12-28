#!/usr/bin/env python3
"""Prepare and reversibly bind the two existing Paseo Codex role aliases."""
import argparse
import fcntl
import hashlib
import json
import os
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "launcher"))
from policy import Denied, Policy, definition_bytes, load_json, require  # noqa: E402
from paseo_skills import enable as enable_paseo_skills, refresh as refresh_paseo_skills
sys.path.insert(0, str(ROOT / 'tools'))
from skill_snapshots import freeze_ref, migrate as migrate_snapshots

ROLES = {"game-role-gameplay": ("gamedev-gameplay", "gameplay"),
         "game-role-unit": ("gamedev-unit", "unit")}
FILES = (
    "paseo-plugin.json", "index.server.ts", "launcher/main.py",
    "launcher/paseo_skills.py", "launcher/native.py", "launcher/policy.py",
    "index.client.tsx", "client/Permissions.tsx", "server/editor.ts",
    "shared/editor.ts", "tools/editor.py", "tools/configure.py",
    "tools/profile_store.py", "server/team.ts", "client/NewTeam.tsx",
    "client/RoleList.tsx", "client/GrantSection.tsx", "client/TeamComposer.tsx",
    "client/RolePicker.tsx", "client/messages.ts", "shared/diagnostics.ts",
    "client/team-selection.ts", "client/web.ts", "tools/discovery.py",
    "server/settings-visibility.ts", "shared/settings-visibility.ts", "tools/health.py",
    "server/health.ts", "client/TeamBoard.tsx", "client/team-board.ts",
    "shared/team.ts", "tools/native_roles.py", "tools/skill_snapshots.py",
    "server/dispatch.ts", "server/reports.ts", "server/install.ts",
    "client/model-picker.ts", "assets/robots.png", "assets/robots.zh-CN.png",
    "launcher/antigravity_guard.py", "launcher/antigravity_hook.py", "launcher/capability_store.py",
    "launcher/guardrail.py", "launcher/native_tools.py", "launcher/claude_guard.py",
    "launcher/claude_hook.py", "launcher/trusted_sources.py", "launcher/codex_grants.py",
    "shared/capabilities.ts", "server/capabilities.ts",
)

# Known installed revisions. Unknown edits must stop the entire upgrade before any file is replaced.
PREVIOUS_FILES = {
    "assets/robots.png": {
        "0efbbc3b159fc6250389ade7b00310a02cc19d2dc32265d375d2840e8d94123f",
    },
    "assets/robots.zh-CN.png": {
        "b375ffdacfe41273ddf1686dbbce897f0ef476e9e9182d3f5fa9a8d3698b5cbf",
    },
    "client/GrantSection.tsx": {
        "37989bc58d0431a44d5f37acc1759b3ac63eb8323bdbfd23017bf36dfcf39e7b",
        "c1b7e3f2204b307dbc53070249b9a010a6a4e6477c4f5a35bbaf6bb622c59372",
    },
    "client/NewTeam.tsx": {
        "1b2027dec1a16385b60f33c511a848a6c7eed773df9f5f0e3854bcf89b495838",
        "228ad55ba83606f244691398d1698da04c1513ee60d8364edab2bd6c254b9902",
        "5c5fdf34bc4c768ba3e8a27f47e14cb3cc9abdd3ac4a203541da2b73f468bab6",
        "67895444182056e283bdb39861462a003268f9bdb86fcb3767c96be4ef054458",
        "872a11e7607421ad0b9e57694c422b85980811689d1daf1fdd1f93ed61f7130b",
        "948367b5d354449cd99e0c95e99196b4a2c5e3378e54cac2cfd4ec949fcc6f3b",
        "9701e37c930a558dd48b4a90008a168216c092833717460a2169b7f11062e9ac",
        "9f8faafa2acd094be6c439316c608d150f449a947dee3b455eed8cec6db93338",
        "a1b898552f3b5691001b5f285425df3b1001ea6d488faf2f83bd41ad72a6ba22",
        "a8fdef3572458204054fc3f4cf562394d59d0fb9b3fa052e1668c2d1e997ef86",
        "b05106680f18985247dcab38949c7d65b2668695fb710fdebbb3a56458477f2c",
        "b64237cfada70ac043537d1c6c9c462248bca41948a03f0243f12dca2cd9efbe",
        "b776dbb44081bc3688e5f2d27a3840d7b298dc2507b51473830cb0e0bbcc0cbd",
        "cde51dc68c35347d6a9706acd374a618bf84365d0b1cb907f50f1aec17853bc2",
        "f9e0f1b3f8aff3635b5b3e58fdf4fc5858614388c3ba383f84275b233b658ff8",
        "fac8e646598c9541e58bb0d8cc9308cccb4655e4fc55f3e662abe12d467a2008",
    },
    "client/Permissions.tsx": {
        "15eb20c3ab4f524a36c277cf1462a7ee069ceccf0c3e6e5f1e93bccffad36937",
        "1a958bdc809506069a0f5db207905e372d98ac632ee7fa3d173e41660f615f45",
        "3d82e342c8810357e6c76d435552b6d491aad89acf4764b6f3bfa39522ec0370",
        "67f26f1128eac15a2131b08f948b83214b42cfdb2b5f3ee64dd87bd5642c661c",
        "6eb7a1e1bd1e5de5d6dfd0818bea7b3096d31e27d415b84ee9a7d29224c93113",
        "91a9f83f6177bc8d5b84a129fd9f972c65a0f6b986bd59422d3086963562af58",
        "a1c736cb30c867f8f39d29d95c7085befdd33820c705f1b77aa26c5b0a9de78b",
        "a433ec73ea979ac661aa9e9c45c5b6f5e50121b3695d2bbc654afbad2930cf43",
        "aa1209756d58ee7c1c433cdd730de30dc93e75e611e7bac1cedc208d1109a917",
        "b59b4fbc1711d6f3a384a11f34fd1e501b08a07fbb20e794c9f8f0ce17371f5a",
        "cb5dc44cd68c9e504998b2df8af6ff33474e87350fecc7157102e49172a73c62",
        "d3f86cc2367afeb46e9a4fec11764665df3b71d2bc742d65cfd28a82b83fcd27",
        "ebaa3e22be85563645e5d0b0b23bf87789b9f9cb76c6ce947983ca00d04b19a0",
    },
    "client/RoleList.tsx": {
        "273863ce8fc2781b50f3fec5051e06ba1d755dffc77f8194695ec5a1faa2da71",
        "73815bf0ea6c4f137f5a7390aaf6ab2d3700144e9c95f6cac41ad7e0c34f6167",
        "85c3c9b5661b29a888b4ef5cdc16cfe0c0d4acbc83e686339e1af4671159cc48",
        "9df7e6a52aa7ae8982fa575041d5bc0f87e1900f3bb19860a99a788e41dc89ee",
        "aaefabf704f1ad1472c370d9b96a90fb716dfa2e061889adc51e02aabf20f596",
        "c595fd4766a08ce0cfc68ee684eacd23269cad32120e2d7d532c47fbd6e7e2cf",
        "da56ed3cdc29e385ac6103deae22b315fe4c40cb256f73bd0ddd3d1b7c99fbea",
        "f70d3d0c287abc00b994cfd1a44c1785dacb7f125e9e1c65a41b8619e2fd98ee",
    },
    "client/RolePicker.tsx": {
        "0d6f13b37deb42b307493176add366c1a01a5775e063aec678e97db3c42cbacc",
        "2aa00574cc6684a4cbd3f26772e93692a36e8551a105fd537139a46d535c4832",
        "2e533fc08ed4e753bf8917577e40c87c7f555682f2d4e24ee27a007d303d6467",
        "377f21e985abcd0966352d2f06937dd30a80101f278388ea2365bb111d17b799",
        "49a6a1de1345632368007d13067ccc0917bd823d0cadb03256e1177d00253d3a",
        "9aaaad79bb6e455a52875da3d718f53480930a5cf3f675f4bee454b45a50bb13",
        "dbbb1bdb4b4b01568d64f39a6bba0c5bcc150223744beb8af00ecf96de1efc35",
        "f14fa1951a284541141ed508dadf34397d8f7cb24638e8366cfa8bc0f5b8d24c",
    },
    "client/TeamBoard.tsx": {
        "1fa5bccf67c6dabb75c40c7a1a59d6488b4765950f784709585747f519ed6ae7",
        "3e68b13c3bc9ceebc73347c6db3d07c6276f5dad46289a9900e3baf017cd1da8",
        "88860fda4dc8711660e41cb4a7dbc6939e6223195a16de1ee72212c9c1134b49",
        "d85f57af1973fcc7a54dd14458e71b744d9957738ef4c5b67f378868a372a5b2",
    },
    "client/messages.ts": {
        "05fee424d1bbb0d3329a82cb7bac98e29b1cc528cf08eb68f033bb7becbdb5e4",
        "12726617ecaadb46a1fc38a539566d4059b86289459701e6231389dbb84c760c",
        "2df637c736d5968b3b69cb74eefb2ca1b857ba125c58ed44eb237bbc302cd9ca",
        "ada8c443dbb1090a46257fa79e2d622be804bf37a502e8e9b6ee06820c65c994",
    },
    "client/team-selection.ts": {
        "080e7cad3536e6ef83fef59ccabe707a6e4b99a04ff57f83610713c9e17fd51a",
        "10471e5865bb1411cae50243b3e278fd88096fef4bde15b22ce3a3fa00df2114",
        "8730e659efc48db62ea2e4f08a4d501cb776ec4cb80a6a01cd263245aabe2187",
    },
    "client/web.ts": {
        "00005e243428d54ee81edaa45812bdac4cb6ae616c0894810cfcf918e573d18d",
        "0d5e8714857e0d549f30e4cacd826e82f81efe347121d6c8d210fa0b00d55299",
        "99f0b2b5048ed8435bc72bc15b62bb884340bcdf1894e6163392c91e3a835aab",
        "c0624b16e33a25e3b949395f2d1e0ac8532aaaf2f450edd37c9782c64db3b08c",
        "eedb03f0ffb785a87b46d04255c94de6ffc0412a8be6d91bcdf77b7137480109",
    },
    "index.client.tsx": {
        "05c3e6894fd63ccefd57da9cfca031d9e4c3f1d17fdfd550217c481fbc076b17",
        "0d4171cdb5531271eb495d420f17f18fb35e4be04b2709856cc4a2a6507ba414",
        "2aa4dc7ebb8f5fa3d0cec55210098f29d857fd63068a2d5ab0cafba75a754cb8",
        "52c59c9be387796bff816dee6037bff904efee27a95dcd4c7a2487df88c4ac28",
        "64b53e447a8cb92ca12066bb4ee89fdf1697bac32d341110fcd7bca43fac95f8",
        "89281df3f9e336ce1043087df5b1d1406ceda651628bdafb68b08f305b53f3df",
        "b9202cd6f587554589e8c4915d8090d5bbb3c4701faf4c2249285153054e4564",
        "d236a7b2e60e3bbdd5f9450235ac1655e6d6c07d3c3a8f171798b03766e25e74",
        "f1f1ae800fb72616246846bd42b56ccef226eb01173e0455b563b4b38c816f78",
    },
    "index.server.ts": {
        "3029ca0904ee7bbfd4457b0be76c5dadd30cd880e566b8dd1b68c9c9f78549f6",
        "353e2e7c0ce2cb7cf4edb238b2f1b41ec62283c5e821796d7ef217eda0ba0151",
        "3a014e743667c470d8df8d684340833a72117ae51f313e0c72546da3a139635b",
        "4e305c83c2402573e18c9747acdfcf45148ca99d4fc25fb38b71575de12f2fc0",
        "7131e190c2938c7f276eeedcdc26fd9351aef6bf0c395dfa24a674a0b71fe8f7",
        "92a159524be813a40625fb7e63d5a227a5c77476c6780714017e3db601c5dce5",
        "a2742d8e91e46bd2afab4056995a245b75805805f20f3d748a772afae4affaa2",
        "a8993d05e716b29543b9243f274c28ab4c0729c11a0418127b7c39ab810ee6eb",
        "bbc470f65319bc195069fabe375cc1cb3b6748a9968cdf1ab066cbe8da5e9c57",
        "c389da224991e95e9c92530a8db22ee75313f9dd6059d048ad0712fff1429f9d",
        "da82d0999dcaa29f821b58d5da5bfee39109993ed031163b18be105f2faa5632",
        "e8d6a19c4fa51d75070be365da4f9a27156b2bbd807755bb2d91fd0b395b6d67",
    },
    "launcher/antigravity_hook.py": {
        "08ec8e815b4c98b51e83abb45a8296afd019d8d5ab8ae6f2446c83ed051c6c18",
        "ee64b892d917a89a8b2db4c18eb0251770c26b35f3030998907904bb65ec6d70",
    },
    "launcher/capability_store.py": {
        "586e65d99241f05dbdd0d68af6bb16bc31044e852b088747eef8fa03ae4dcd8f",
        "83a653ad3e052119def976ad1a94715f365305a939d0eb4be90f7f69f2764c5f",
    },
    "launcher/claude_hook.py": {
        "23671cc7f712994a515d8b9e5b42705204f572c5de9e0bdfe2bc6557facc3d55",
    },
    "launcher/main.py": {
        "0c9e3a46a9e51c6b1452f2178ad0a2a2e7e610c65495f24f5c745d0adefab014",
        "5a6ac681e54ece71760bb0f6c5249406a729a6eff88e62750bff56536380a3fc",
        "869326aa194b8bfddf21f28e3a877df3f74397ffc6b6f264a3380d8a7fee896f",
        "94b579e03e4853b5253b8c78316778b5bdf92371e1bc9b46c07b3df711c3b7a0",
        "cc2a7248eaa0f1aaef266bbf8ecb34129659c75617205512ad4b38d86a4a6ebf",
        "d34f0b2a0096274e4b3aaf36116a672bb987d96f36678264b46653ba8ca82932",
        "e082f2b55a3bee25665dd8d488d341ad3c792b98c762aa14ab13f9bd258ee438",
        "f0fc075a643ba33c924e3fc4ab6d4a053982489b3c65a8a1a78b086d6f9e612b",
        "f8a81d68b4c83097f89990698e0abb2e7c55b1599b8540a4be662b55396581c5",
    },
    "launcher/native.py": {
        "3c00d7cfd1cf9fdff89a7022227ff3af7356646a2c9904593f32c53ef0d0b6fa",
        "7078fedab4cad75385af6045b562203441df61d55dce9585b3e4be82cae4ec5f",
        "93864165cb954d0f997f75a4acddb3c6589944ab82bb9d4b029dfe80123805ab",
        "b65268ce1d4cbb84a1ee51a473dc73f9dd0b6eb2cf83561ca201aa46491c45bd",
        "b73cc693e30b0c6bab543bd160e7b5bb88277e781c4b82785b60c290c8f2a21c",
    },
    "launcher/native_tools.py": {
        "ecc2cd8fbc09b495ceabeac3b5d45d62456322cc6ea79c71001e77ecb5ff8d74",
    },
    "launcher/paseo_skills.py": {
        "4b7cc7b8a80387f032b3779202354da4ea73d0e03e9649f96efc7467843c71da",
        "5b94d87b97886484fd8e4a659e2b24a9d3880856e665869101fe9c971610ef95",
        "eabb288354301d0033f851c46a3b6324a95e23ab61fb7a28c6efe58d06e7254c",
    },
    "launcher/policy.py": {
        "14345443a1b19306cf2bfb465d9cb7e33bed4860c6ae4d4b37239baa9eb4994d",
        "2a0df3cf2b8d6d3846a387c26d6da23823d1f3ec589309cd0761476021fe2f1a",
        "9595bcf7108c11dff2bc7a081feac5ed2ed4fcac155dff2a482a8423b4c1458f",
        "a8860f7300f89219d4491c6cd24a5e58bdd2f9f2939300df90a0a4a160d51565",
        "b0eefc0e19f6d7ae6be2a4ced9821c4cbbbb317d6e25214c54f84e6a3a8a03a9",
        "bfe90396e0471dd167f192268d5582d32506de56fd1eb3c87935edb3bef242b6",
        "f9a351173ed58c72db8e7c9d4dfe320a6586c5f8529374efd0cd45ca614c63d6",
    },
    "paseo-plugin.json": {
        "1855c18a8da63ca5cfd22375848f2a4833d2bd9ce19553be7ea940e7ba31eb7b",
        "2306c62ceb9efa2fbf7dc9a1686a665a1197190dab1479fe0436735babefee33",
        "2cc1105f434a9bffa0b683ee0ae0839b59a6cb6eb590f9bf1d86b8dee0f0e949",
        "34825acb49db4bb71e07db6665e081a205e4d6e26ff2796e292a71e8445414b2",
        "39ed1220493342a4fc7946647de4949e6c321dd6205a1e6b9019110e7e3ac11f",
        "51bd8e928101a0356defe6291b8a1744f8504bd1dfa4d79fd9daa7971bf38fae",
        "5b41fd6363b59f6c2205d0086e0b65c7995e4ce30f675f8b3592c6c0c7fd1f5b",
        "66a5b838a086f36fc7eefd6ccfc5bda9b2176e8a864fe567b9e7fd06fbdd3f3e",
        "8a8f5dbe8a3d97043d820ede66b0ae6ba1c48eae2dc0df3a074a95fe076f90be",
        "e96c6dd84acbde07c27b68167c5bc1918005a0f9fc6152a6debe38467d34aeda",
        "fb956e21897a6950fbb80d82876aaf635f65782d3412379f0bea518daaca615d",
        "fd90c3a08b5eafb3a31783cc1b157e235fd9754c1f7abf776134b28a6aa57c47",
    },
    "server/capabilities.ts": {
        "0a1b8985f19f34c1a02e0cf7d5c05349cac26b421e6486ade0b114367490d054",
        "690debf73d3ff70d174bc10c815f46fbcfad5f0306507f3fc9bc0013d91b11de",
    },
    "server/dispatch.ts": {
        "0822db5917e2f1d979d39ecb73fe2d8cdde3788efa3f40f7ca28227bd79250f3",
        "2c66c5ed4c927f4202704df5e586cd933a21958509ebde01f44a2cf5a5328769",
        "adbe2fd3a04d52b1daf392ded681558f4392c91ef1965c8a1219f6a216ce8e80",
        "e35390652eb920ba4cf8a27899a844b224c0da7f8a9fceffccedde4ad37f6034",
    },
    "server/health.ts": {
        "2f98669f09f2b03d57f322c9191275618b4fc2402b3aaa6e3857610cc72ea2b1",
        "9c81f9dec08f42fb1ee7fe23b7e0134c35a81e36405e75d3b424ed2ce887f292",
    },
    "server/reports.ts": {
        "8d1907fefb2a2e2014e8c45412833af6a5f1c35d0fb968390a8c58ba5245555d",
        "a88911548398f285e37d49e6de5bf04c3478104cb5e762cc38d7825b4ef09ed2",
        "ba7894d43b7ffa8e772095040ce8d9b5fb47e71bd43df4fbfe614e75c3ab446f",
        "d735e773725e0a88a351798e1bdb3e33fc21fa0865391b37b8bff8d54968bc04",
    },
    "server/team.ts": {
        "10a633b6ab4eec8be76f0fc69e354763f6ad078d3c6d85d9170c130bc45012f8",
        "464012e5489856ed4535e1b8becde956e49aea86ea5537a1ff0baba0852b9547",
        "48f900d55bf9c12c0de0950f05c25a44cbdbd9a27ff21707829c350c1fa71128",
        "5016d2e4da259d01b91e8044c6d536a794e3449e6fe896904189fe0cd2a11d40",
        "5d86d7b6e6d430cdd55abd1c36c1864880068c23b117025d34fe2e60c0a90674",
        "798013146b8010f95beb2af7799dc2e836d2a73ccb93468aa4098d3eaa59a293",
        "87418e6fc9907f02d6b01933b650d57c1f68e5862d357d1a131e88ebead1868f",
        "97072f4960262f5a6d04b4d991ea83033928eaf66fb5035eb1f6807749973f17",
        "c6b47f3c489a8018480682efc8f9401c0e8c1f0e2fb7232f5a614b2d5c19b8f9",
        "cde578012ad05bf8fbd9e6f4bdbdb677bd3ddc4e17bfebaf8168c9816efac91f",
        "d00227c28f3e178f903a30d751f74ebd7e41153c137f3f1a55e5041a50989d4b",
        "d779a1dee02d1905588416c982275dbd621bdd2882e74f628c1ed90031feaad4",
        "dbda39187d11dd0d3c4c74e5f5f4154abe8a270e8be136bec3180a6c1d1d89b6",
        "ddac619ef115b66193c110224172c8534565f31488b9c9202309fb0757fe9c92",
        "deb8f07053383f719f91480481edd397a6f5620be21a4c3b01470ddf3b242646",
    },
    "shared/capabilities.ts": {
        "dda1337fa8596a42108cac8b340111929b721670ab578c703d539c88eb165d40",
    },
    "shared/diagnostics.ts": {
        "14e6f2de04998a830ad35059d7bbf1671905b0fd7cc46e50d882ff3c8230a7ad",
        "5d8bb1d85671278d12123b7903266ccd5d608282546bec75e1d0705009d07035",
    },
    "shared/editor.ts": {
        "02662fd70ea145d0e73f71d562667964dc6b38db23a2c7b07f213936e52d901f",
        "2d44960c5e22b4160f483ac12f5f4ee0bb4628206f6d8f9ac4c4b79de965c1e9",
        "434985650f5913eb81e0d2b91df73a9d5651880865188226d8cffbad88500c81",
        "55c53e6936e66195cd1a3038e78842faf9e430a931daf5aaf9c61fcc0b03c873",
        "6ef475a85dd0b5b7f44695c077f1a3dbf60e902f14e14458d045f4bea965d02c",
        "808d2f73e9f998d8cd198263f653cc0acde43436014d1b09143f150b1feeec71",
        "a0e0cff4c3ef9ae78fa3feaa62dc1341cb5c900ee012e572ae72fa0f80ba1376",
        "a30383a03e7b8bf32e8ae44fc942bd016c15a691a09968c852b983f25de03a1b",
        "caa1b902e8a112882795029343e5ddb827e19203b713778ab0d82aa3e434944f",
        "cd5708a33b1173ca00b455f6b75e67c52a70abc1bb286376eeee896a4c96d888",
        "f19e2e8fde7d36a9570633f64583082e497cfc85959c01abd2f7fb9d67ad9a48",
    },
    "shared/team.ts": {
        "205791077ce6e4da2af5268c98f56220fd2e47fe5dc66ee2089479d6698e04d9",
        "21a07baebc8feed386c8cbae504cd4c66ff45dff38bd85111911b901b96a71ce",
        "21a85e5035778ed6a306eb07e2612c1708bf60a62e8742f3f98a98644ae609b8",
    },
    "tools/configure.py": {
        "06c13c3d1cc9f80e020a9777c8c18d81c327a79326a8f21fa2f5c9a2a7503d2a",
        "09f5c5a904dda73d401f6f1b103e875c03445c4424283c8f38d3bb6d37a14bdd",
        "0db20223ca8f4434d5b82a9e21d56b447df33d328dd8a79b26424e43d831ffad",
        "18bae9585b423b5613a08406e309d884e0487fa48eed36c085e6ba4de73a0183",
        "19ec310e978a2b22f9f742cce64fba3095a6ad00b4a488339ab8c5b24bceb287",
        "273b849ebb670bcfd2636b43a3d628015277df89dd35cad08459e57a4cc0ce23",
        "35cc6e4214d2f51747bf2df658ff71f318490cbc919c5b5426979af9d290e37a",
        "3988e212470ddc71b1623a38dd1782c775ac5963f8dcf624ac7c8331a697fc5f",
        "3cde08fc3e18a73c1b92504342d5f8f2d7eccc75507fca140f7ac24905609227",
        "3e2b2d7d519c909aa46aada28460aaf49f24623e72334584c2a95d361f834d90",
        "3f3821e30c18e06c70c60a640c566295194d9bd9752c9bc52301308ce0561df8",
        "49f8930859bba9be047a6dbcbc6007b651aab2425e3ac69398542d2bb29080b0",
        "50632a6da716eda1151015701859c71e5129c130f0a936e777d8cfd25e8105a3",
        "564d8f6914d985a4e97312309c980b2df53ee4a2f58a4139f0041bda38f746d7",
        "5c741eb418ce51513ebdee5f9aa25e811af8304a37066a365f36fd4098542c68",
        "5e1202d7631dfffcb4e2947d4444dd676d3e2f21a4018e34efc9b331a7e10583",
        "6190281b80b8fe502a392662019698ae4a98e950a44f0a6d90d67954cc1b3c8d",
        "6264a41de2df6a97cd7c5856558aa7160992046cf9c8b759cb27bc2754be9ced",
        "69afd0deaef9aad02167dc204ab3215c11517327c46daab6166b7e674be8ecf7",
        "7bc68d6bca17fb355ea9ea2066a0baa1b12f7a15622c8a9f5e6cb9c6f68970a0",
        "7f440e1e7677a6f659b5189ca8ba3ea7311141dbd9b23ab9f933aa6442e02859",
        "80b07aa9478d0a0483fe128758c6916cf3a4bd111b7b6277bc62a0b4fb887162",
        "834c945fa843d149a0b8cf49e9ba53fd718b45ebeb591c5900e227bcca46e8ad",
        "88e9b9731235a121e17cdab72e347f1dd3679957544d21664791ef8bdd92b7db",
        "8967fbebf49f3c05934bf327f7e6ca411c12dccc1677a32d5ac0a5cdd6081c93",
        "8f0e304aa886f2ef489d18a7c3c33d484d53b583ac36e95c033617de225b9c36",
        "9aa3eeb480d61ece9395c6ffafbdde718eecf6d4f6344b602e34f3282ba16987",
        "9efdf552fc3142447c3dec225e8c959dd2c37f7b19489251324574e6fbcd7bae",
        "a2102d1e8664b9a657f8e9c63c3d8ccf0999eb6d553d3ed999b167f2e16ee64e",
        "ad3ce79b93e3bccd8fe295b035cda23935db7ff78972d002649fae37361ba775",
        "b0418aed3df0d200d680d3066754acb7f86889e2ce246f50985b09487e447ca4",
        "b3a5d36b62da62a271e427c72bf4ab877037a92853943f3161197ab45b18dd5e",
        "b8b47010bfe18ef6ebd84eb667cfd5e0a2f29595b3371b04fe669d4d374d707d",
        "bf18bf73c26049c6129f7c7e79babb7cec2d318c1262347bdb6abc77ec444372",
        "c3f423a7075931c026c4f35a33b83f73035adf4d4fe9cf757a6f24d5f668870d",
        "c81177083301f6c0bc3806850725a68e7d437aa8a35f7f6f251af5b20b3700cd",
        "c869218c62b5819e72387c836c0a792e77f87c92355009e23a06b6724fcde102",
        "cdcb739c44714acd12c48edbd10b2815294142ad5197d438aa544bff2468a405",
        "ce17e26c58d59f2987073e37e813682abb63caf0532df2ebac0dd4243dfec1f7",
        "d5d03a262f8f0d51fdccb5e647667fef26d27f1beb7054d52d988ceb1b6674ee",
        "dee44bd1b50f48db7594b261d300776e9e0dbcc386c9cb6bc76d5cc825afe983",
        "e579dcb289891f0aed9814a2f84dbc4c857806e85b35a6e1ecd9586e563d907d",
        "e687905728d498fe0179b5baae5f9ea464471267e2ca29aeb0552d0f42a2a4ee",
        "f1bdcdc678ddf1f1adc94cf3aac7f2a4fb3c9de769800930e3cf5d71d256bd7e",
        "f79e92b3931116b292b0c56ab691ba4eb1ec67617655f54d0dda228c226bd1bd",
        "f9800819a10e3f2463017d1be93fe77221d18d052ea90b21a95c63a8a0bd5439",
        "fab7da8a0f1b6fa13a1cf231c771b2082fe07b8d52e3343262a604be5e67b652",
    },
    "tools/editor.py": {
        "0d69b5285e67c7f99b5edfed494891080e830c22f5b4ee5ebbd5239e7b65072d",
        "107bd29ec6edf4f672b3bcd9ce61ba08813f168c92d653eb8e3f09f05d9b224c",
        "1310b8fdbe29287dedca20b14eb3bc9719d1a92fa996f3b65be220ef7fed1c51",
        "1daaf09258b1d151d934749b8e042d60eb39796f219045e519c81add2c47a94b",
        "2e4e8ab61dff9ed66ab3060d3acfde5e2582928667dfb74f2280daa6c617f799",
        "3a59d3988ab40c193943b81a47730bd33c5f0dca652c93bb7f5e43d9ef713cbe",
        "45b2159351ec0de980175dad3bed4958135dcda9c35cd866d58d32cd42c9b831",
        "52424a67125c4b5aaa663ef49fb88014224fe0fec683c78b87f4e3f5977e8c2a",
        "6dbba78df461f7bc5dd420c5e580ff8369b25489dfa743b8b517dc24a9edf1de",
        "6f823c91bb1f2ff8f03b5c0d08fcdc1bbafd7e70630cba68625a23ebcc37cb18",
        "b081172216800758cb24b56a45cd04b0fcda7f4ea252a8eae35e00dfc1569d81",
        "b4022c9d929c1fe85ebb163fdbea3f3bfbbd50ef09706263c1043b20b47a10b0",
        "bb93123c9b37c068cca2f4f7144a625aec80fc63794be01f7f7b185115dc897a",
        "d8927f2ef2da311a720bfec6672c79b53b283e38dea6e0ec5d1d685b0009156c",
        "e8a5e47f9f0616cff982b16c63ab87d7cf3c492c65ae0235cb50eaa79610bec6",
    },
    "tools/health.py": {
        "15c0e32b67275a8c4449412b4433875fc86867452f288d834a28fb4ca2bcf780",
        "2aa5b828ddc8a7969c9a2e348446c832af55597fa660871f6feafadb0300e9d2",
        "8c941a951c468d623052deae3b8dbbec9392909a754fb226d44a156a05ffdca2",
        "92f8a727788f69f9302f3b5ff1599e64f835877318c04935e5f22e3018569829",
        "ec5b0f43d35424dbdcb10fe39dc2f185c07096f337cb5f7516822fa2c1fabefb",
    },
    "tools/native_roles.py": {
        "36bb952880278dbaf5c47a4543d5624aee812b62d4e4dc0355c480400ed3db2b",
        "d62152f34fa864e175daa373209f73b0a00bbf5f81ace471704dd669608eefe2",
    },
    "tools/skill_snapshots.py": {
        "8eea2da0f34b2f77d4d37adf407ddbcb66916aa3f770328af36bdcc0b86c2613",
    },
}


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def replace(path, data, previous=None):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".role-stage-")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if previous is not None:
            require(path.read_bytes() == previous, f"concurrent edit; retry: {path}")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def pin(path, field, *, directory=None):
    real = path.resolve(strict=True)
    ref = {field: str(real), "sha256": hashlib.sha256(real.read_bytes()).hexdigest()}
    if field == 'path':
        require(directory is not None, 'skill pins require an immutable snapshot destination')
        return freeze_ref(directory, ref)
    return ref


def import_role(provider, alias, selected, saved, role_dir, directory):
    cmd = alias["command"]
    require(alias.get("extends") == "codex" and len(cmd) >= 3 and cmd[2] == selected
            and Path(cmd[1]).resolve() == role_dir / "role-catalog.cjs",
            f"unrecognized existing role bridge: {provider}")
    require((len(cmd) - 3) % 2 == 0, f"invalid legacy command: {provider}")
    microsoft = {}
    for flag, setting in zip(cmd[3::2], cmd[4::2]):
        require(flag == "-c", f"unsupported legacy flag: {provider}")
        entries = tomllib.loads(setting)["mcp_servers"]
        require(len(entries) == 1, f"ambiguous legacy MCP policy: {provider}")
        name, entry = next(iter(entries.items()))
        if entry == {"enabled": False}:
            continue
        require(selected == "gameplay" and name == "microsoft-learn" and
                set(entry) <= {"url", "enabled_tools"} and not (microsoft.keys() & entry.keys()),
                f"review legacy MCP setting manually: {provider}")
        microsoft.update(entry)
    if microsoft:
        require(set(microsoft) == {"url", "enabled_tools"}
                and microsoft["url"] == "https://learn.microsoft.com/api/mcp"
                and isinstance(microsoft["enabled_tools"], list)
                and all(tool in {"microsoft_docs_search", "microsoft_docs_fetch", "microsoft_code_sample_search"}
                        for tool in microsoft["enabled_tools"]), "unrecognized Microsoft Learn grant")
    return [pin(Path.home() / skill, "path", directory=directory) for skill in saved[selected]], microsoft


def profile_check(config, roles):
    for provider, role in roles.items():
        matches = [p for p in config["daemon"]["agentProfiles"]
                   if p["provider"] == provider or p["id"] == role["profile"]]
        require(len(matches) == 1 and (matches[0]["id"], matches[0]["provider"]) == (role["profile"], provider),
                f"missing or ambiguous saved profile: {provider}")
        require(config["agents"]["providers"][provider].get("extends") == "codex",
                f"provider does not extend Codex: {provider}")


def bundle(directory):
    changes = []
    for item in FILES:
        path = directory / "bundle" / item
        require(path.resolve() == path and not path.is_symlink(), f"invalid bundle path: {path}")
        desired = (ROOT / item).read_bytes()
        current = path.read_bytes() if path.exists() else None
        if current == desired:
            continue
        require(current is None or hashlib.sha256(current).hexdigest() in PREVIOUS_FILES.get(item, ()),
                f"different installed program; review update: {path}")
        changes.append((path, desired, current))
    if changes and (directory / "bundle").is_dir():
        # Validate all old hashes first. Back up the working installation before
        # the first replace, even when the package is installed from its own bundle.
        backup = Path(tempfile.mkdtemp(prefix="backup-robots-", dir=directory))
        shutil.copytree(directory / "bundle", backup / "bundle", symlinks=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for source in (directory.parent / "config.json", directory / "policy.json", directory / "native-roles.json",
                       directory / "sources.json", directory / "previous-commands.json"):
            if source.is_file() and source.resolve() == source:
                shutil.copy2(source, backup / source.name)
        print("Robots upgrade backup:", backup)
    python = directory / "editor-python"
    if python.is_symlink():
        require(python.resolve() == Path(sys.executable).resolve(), "editor Python interpreter has changed")
    else:
        require(not python.exists(), f"unexpected existing file: {python}")
        python.symlink_to(sys.executable)
    for path, desired, current in changes:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        replace(path, desired, current)


def runtime_is_current(directory):
    """A daemon reopen can run while a profile editor holds the installation lock."""
    bundle_path = directory / "bundle"
    if not all((directory / name).is_file() for name in ("policy.json", "sources.json")):
        return False
    python = directory / "editor-python"
    if not python.is_symlink() or python.resolve() != Path(sys.executable).resolve():
        return False
    for item in FILES:
        target = bundle_path / item
        if not target.is_file() or target.resolve() != target:
            return False
        if ROOT != bundle_path and target.read_bytes() != (ROOT / item).read_bytes():
            return False
    return True


def bootstrap(directory, cfg):
    policy = directory / "policy.json"
    if not policy.exists():
        providers = cfg.get("agents", {}).get("providers", {})
        wired = any(isinstance(v.get("command"), list) and str(policy) in v["command"]
                    for v in providers.values())
        require(not wired and not (directory / "previous-commands.json").exists()
                and not (directory / ".profile-transaction").exists(),
                "已有受管角色记录但策略缺失，请恢复原 policy.json")
        codex = shutil.which("codex")
        if not codex or not os.path.isabs(codex):
            codex = None  # Native roles do not require Codex.
    bundle(directory)
    if not policy.exists():
        replace(policy, encode({"version": 1, "codex": codex, "roles": {}}))
    if not (directory / "sources.json").exists():
        replace(directory / "sources.json", encode([]))


def prepare(home, directory, cfg):
    bundle(directory)
    policy = directory / "policy.json"
    if not policy.exists():
        role_dir = (home / "role-tools/skill-visibility-v1").resolve(strict=True)
        saved = load_json((role_dir / "roles.json").read_bytes())
        roles = {}
        for provider, (profile, selected) in ROLES.items():
            skills, server = import_role(provider, cfg["agents"]["providers"][provider], selected, saved, role_dir, directory)
            mcp = {}
            if server:
                source = directory / "microsoft-learn.json"
                desired = encode({"microsoft-learn": server})
                if source.exists():
                    require(source.read_bytes() == desired, f"review existing MCP source: {source}")
                else:
                    replace(source, desired)
                mcp["microsoft-learn"] = pin(source, "source")
            roles[provider] = {"profile": profile, "skills": skills, "mcp": mcp}
        profile_check(cfg, roles)
        codex = shutil.which("codex")
        require(codex, "Codex CLI not on PATH")
        old_commands = {p: cfg["agents"]["providers"][p]["command"] for p in roles}
        backup = directory / "previous-commands.json"
        if backup.exists():
            require(load_json(backup.read_bytes()) == old_commands, "existing rollback commands differ")
        else:
            replace(backup, encode(old_commands))
        replace(policy, encode({"version": 1, "codex": codex, "roles": roles}))
    migrate_snapshots(home, apply=True, locked=True)
    if not (directory / 'sources.json').exists():
        replace(directory / 'sources.json', encode([]))
    before = policy.read_bytes()
    saved_policy = load_json(before)
    roles = saved_policy["roles"]
    games = {"gamedev-" + k for k in ("lead", "design", "gameplay", "presentation", "unit", "qa", "build")}
    for role in roles.values():
        if role["profile"] in games:
            role.setdefault("category", "游戏开发")
    profile_check(cfg, roles)
    for provider in roles:
        Policy(policy, provider)
    if saved_policy != load_json(before):
        replace(policy, encode(saved_policy), before)
    print("Policy:", policy)
    print("Plugin directory:", directory / "bundle")


def bindings(home, directory, cfg, raw, restore):
    policy = directory / "policy.json"
    backup = directory / "previous-commands.json"
    if restore:
        require(backup.is_file(), "no saved rollback commands")
        roles = load_json(backup.read_bytes())
    else:
        roles = load_json(policy.read_bytes())["roles"]
        profile_check(cfg, roles)
    current = cfg["agents"]["providers"]
    launcher = directory / "bundle/launcher/main.py"
    require(restore or launcher.is_file(), "run prepare before binding")
    previous_bytes = backup.read_bytes() if backup.exists() else None
    previous = load_json(previous_bytes) if previous_bytes is not None else {}
    for provider in roles.keys() - previous.keys():
        # New aliases with a plain native command have no CLI policy flags to lose.
        # More complex aliases require an administrator-reviewed migration of the command.
        cmd = current[provider].get("command")
        codex = Policy(policy, provider).codex
        require(isinstance(cmd, list) and len(cmd) == 1 and Path(cmd[0]).resolve() == Path(codex).resolve(),
                f"cannot automatically migrate custom command: {provider}")
        previous[provider] = cmd
    if not restore and (previous_bytes is None or previous != load_json(previous_bytes)):
        replace(backup, encode(previous), previous_bytes)
    for provider in roles:
        if not restore:
            Policy(policy, provider)
        command = [sys.executable, str(launcher), str(policy), provider]
        actual = current[provider]["command"]
        same_launcher = (len(actual) == 4 and actual[1:] == command[1:] and
                         Path(actual[0]).resolve() == Path(command[0]).resolve())
        require(actual == previous[provider] or same_launcher,
                f"provider command changed independently: {provider}")
        current[provider]["command"] = previous[provider] if restore else command
    if load_json(raw) != cfg:
        replace(home / "config.json", encode(cfg), raw)
    print("Restored role commands." if restore else "Bound role commands.")
    print("Reload the same Paseo daemon to apply.")


def migrate(home, directory, cfg, raw):
    """Adopt existing saved Codex roles and their explicit grants before rebinding."""
    migrate_snapshots(home, apply=True, locked=True)
    policy_path = directory / "policy.json"
    prior = policy_path.read_bytes()
    policy = load_json(prior)
    backup = directory / "previous-commands.json"
    old = backup.read_bytes()
    commands = load_json(old)
    bridge = home / "role-tools/skill-visibility-v1"
    skills = load_json((bridge / "roles.json").read_bytes())
    for profile in cfg["daemon"]["agentProfiles"]:
        provider = profile["provider"]
        if provider in policy["roles"]:
            continue
        alias = cfg["agents"]["providers"][provider]
        cmd = alias["command"]
        require(alias.get("extends") == "codex" and len(cmd) >= 3 and
                Path(cmd[1]).resolve() == (bridge / "role-catalog.cjs").resolve()
                and cmd[2] in skills and (len(cmd) - 3) % 2 == 0,
                f"review unrecognized role bridge: {provider}")
        role = {"profile": profile["id"], "category": "游戏开发", "skills": [pin(Path.home() / path, "path", directory=directory) for path in skills[cmd[2]]], "mcp": {}}
        entries = {}
        for flag, setting in zip(cmd[3::2], cmd[4::2]):
            require(flag == "-c", f"unrecognized legacy argument: {provider}")
            parsed = tomllib.loads(setting)
            if set(parsed) == {"shell_environment_policy"}:
                module = alias.get("env", {}).get("PLAYWRIGHT_MODULE")
                require(module and parsed == {"shell_environment_policy": {"set": {"PLAYWRIGHT_MODULE": module}}}
                        and Path(module).is_absolute() and Path(module).is_dir(), f"review shell setting: {provider}")
                role["playwrightModule"] = module
                continue
            require(set(parsed) == {"mcp_servers"} and len(parsed["mcp_servers"]) == 1,
                    f"review legacy MCP argument: {provider}")
            name, fields = next(iter(parsed["mcp_servers"].items()))
            entry = entries.setdefault(name, {})
            require(isinstance(fields, dict) and not (entry.keys() & fields.keys()), f"duplicate MCP field: {name}")
            entry.update(fields)
        for name, entry in entries.items():
            if entry == {"enabled": False}:
                continue
            if name == "node_repl" and entry == {"enabled": True, "enabled_tools": ["js"]}:
                user_home = alias.get("env", {}).get("CODEX_HOME") or os.environ.get("CODEX_HOME") or Path.home() / ".codex"
                source = (Path(user_home) / "config.toml").resolve(strict=True)
                signed = definition_bytes(source, source.read_bytes(), name)
                role["mcp"][name] = {"source": str(source), "sha256": hashlib.sha256(signed).hexdigest(),
                                     "scope": "definition", "limit": entry["enabled_tools"]}
            else:
                require(name == "chrome-devtools" and set(entry) == {"command", "args", "enabled_tools"},
                        f"review explicit MCP before migration: {provider} / {name}")
                source = directory / "chrome-devtools.json"
                data = encode({name: entry})
                require(not source.exists() or source.read_bytes() == data, f"existing source differs: {source}")
                if not source.exists():
                    replace(source, data)
                role["mcp"][name] = pin(source, "source")
        require(provider not in commands or commands[provider] == cmd, f"rollback command differs: {provider}")
        commands[provider] = cmd
        policy["roles"][provider] = role
    profile_check(cfg, policy["roles"])
    data = encode(policy)
    with tempfile.NamedTemporaryFile(dir=directory) as staged:
        staged.write(data)
        staged.flush()
        for provider in policy["roles"]:
            Policy(staged.name, provider)
    # Backups and policies precede binding. Re-running recovers an interrupted migration.
    if commands != load_json(old):
        replace(backup, encode(commands), old)
    if policy != load_json(prior):
        replace(policy_path, data, prior)
    bindings(home, directory, cfg, raw, False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["bootstrap", "prepare", "bind", "migrate", "restore", "trust-paseo-skills"])
    parser.add_argument("--home", type=Path, default=Path.home() / ".paseo")
    parser.add_argument("--paseo-app", type=Path, default=Path("/Applications/Paseo.app"),
                        help="Trusted local Paseo Desktop app for bundled skill updates (macOS)")
    args = parser.parse_args()
    home = args.home.resolve(strict=True)
    directory = home / "role-allowlist"
    directory.mkdir(mode=0o700, exist_ok=True)
    require(directory.resolve() == directory and not directory.stat().st_mode & 0o022, "untrusted policy directory")
    if args.action == "bootstrap" and runtime_is_current(directory):
        return
    with (directory / ".install.lock").open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        raw = (home / "config.json").read_bytes()
        cfg = load_json(raw)
        if args.action == "bootstrap":
            bootstrap(directory, cfg)
        elif args.action == "trust-paseo-skills":
            enable_paseo_skills(directory, args.paseo_app, Path.home() / ".agents/skills")
            changed = refresh_paseo_skills(directory, locked=True)
            print("Trusted Paseo app:", args.paseo_app)
            print("Refreshed skills:", len(changed))
        elif args.action == "prepare":
            refresh_paseo_skills(directory, locked=True)
            prepare(home, directory, cfg)
        elif args.action == "migrate":
            migrate(home, directory, cfg, raw)
        else:
            bindings(home, directory, cfg, raw, args.action == "restore")


if __name__ == "__main__":
    try:
        main()
    except (Denied, ValueError, OSError, TypeError, KeyError) as exc:
        sys.exit(str(exc) if isinstance(exc, Denied) else f"Invalid installation input ({type(exc).__name__}): check config, existing role bridge and source files")
