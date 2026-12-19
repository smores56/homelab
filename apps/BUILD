# Python source and test targets for the apps tree. Pants infers imports
# between these packages and from the tests' bare fixture modules.
python_sources(
    name="agent-egress",
    sources=["agent_egress/**/*.py", "!agent_egress/tests/**"],
)
python_test_utils(
    name="agent-egress-utils",
    sources=["agent_egress/tests/agent_egress_fixtures.py"],
)
python_tests(
    name="agent-egress-tests",
    environment="remote_hermetic",
    sources=["agent_egress/tests/test_*.py"],
    dependencies=[
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//:f_8356d81e4534",  # uv.lock
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
    ],
)

python_sources(
    name="agent-media",
    sources=["agent_media/**/*.py", "!agent_media/tests/**"],
)
python_test_utils(
    name="agent-media-utils",
    sources=["agent_media/tests/sidecar_fixture.py", "agent_media/tests/fake_immich.py"],
)
python_tests(
    name="agent-media-tests",
    environment="remote_hermetic",
    sources=["agent_media/tests/test_*.py"],
    dependencies=[
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//:f_8356d81e4534",  # uv.lock
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
    ],
    overrides={
        "agent_media/tests/test_mail_corpus.py": {
            "dependencies": ["//tests/fixtures/imap:imap-corpus"],
        },
    },
)

python_sources(
    name="shared",
    sources=["_shared/**/*.py", "!_shared/tests/**"],
)
python_test_utils(
    name="shared-utils",
    sources=["_shared/tests/__init__.py", "_shared/tests/proxy_contract.py"],
)
python_tests(
    name="shared-tests",
    environment="remote_hermetic",
    sources=["_shared/tests/test_*.py"],
    dependencies=[
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//:f_8356d81e4534",  # uv.lock
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
    ],
)

python_sources(
    name="tinyfish-proxy",
    sources=["tinyfish_proxy/**/*.py", "!tinyfish_proxy/tests/**"],
)
python_test_utils(
    name="tinyfish-proxy-utils",
    sources=["tinyfish_proxy/tests/__init__.py"],
)
python_tests(
    name="tinyfish-proxy-tests",
    environment="remote_hermetic",
    sources=["tinyfish_proxy/tests/test_*.py"],
    dependencies=[
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//:f_8356d81e4534",  # uv.lock
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
    ],
)

# Non-host bats targets

files(
    name="f_81dc9cd070eb",
    sources=["BUILD"],
)

files(
    name="f_5f80b7fdd095",
    sources=["agent_egress/image/Containerfile"],
)

files(
    name="f_d06d83a0aa72",
    sources=["agent_egress/image/requirements.lock"],
)

files(
    name="f_21a0df7c3d92",
    sources=["agent_media/README.md"],
)

files(
    name="f_ef9baffafb2c",
    sources=["agent_media/image/Containerfile"],
)

files(
    name="f_bf41d455bf04",
    sources=["images/agent-runtime/Containerfile"],
)

shell_source(
    name="f_669b94e241a9",
    source="images/agent-runtime/todo",
)

files(
    name="f_c1c5fca4637b",
    sources=["images/agent-runtime/todo.cfg"],
)

files(
    name="f_506832c20903",
    sources=["images/assistant/Containerfile"],
)

shell_source(
    name="f_5d995f58ce97",
    source="images/assistant/entrypoint.sh",
)

files(
    name="f_1f0f580d51f6",
    sources=["materia/MANIFEST.toml"],
)

files(
    name="f_9bf06d082df1",
    sources=["materia/components/agent/MANIFEST.toml"],
)

files(
    name="f_bf5603a9f9ce",
    sources=["materia/components/agent/agent-backup@.timer"],
)

files(
    name="f_b269f49b1332",
    sources=["materia/components/agent/agent-collect-calendar.service"],
)

files(
    name="f_849445169643",
    sources=["materia/components/agent/agent-collect-calendar.timer"],
)

files(
    name="f_945033dfa474",
    sources=["materia/components/agent/agent-collect-finance.service"],
)

files(
    name="f_2fc1edc632fe",
    sources=["materia/components/agent/agent-collect-finance.timer"],
)

files(
    name="f_26fc151939e3",
    sources=["materia/components/agent/agent-collect-sync.service"],
)

files(
    name="f_9a167c19fbbd",
    sources=["materia/components/agent/agent-collect-sync.timer"],
)

files(
    name="f_70d151af83b6",
    sources=["materia/components/agent/agent-collect.network"],
)

files(
    name="f_c96e4d817547",
    sources=["materia/components/agent/agent-config.container"],
)

files(
    name="f_f49141e88b1a",
    sources=["materia/components/agent/agent-egress-proxy.container"],
)

files(
    name="f_34607c221a4a",
    sources=["materia/components/agent/agent-egress.network"],
)

files(
    name="f_7ee78c8f0c57",
    sources=["materia/components/agent/agent-egress.nft"],
)

shell_source(
    name="f_1c288703eb21",
    source="materia/components/agent/agent-egress.sh",
)

files(
    name="f_d1a38ee367da",
    sources=["materia/components/agent/agent-ffs.network"],
)

files(
    name="f_d098c49d4a91",
    sources=["materia/components/agent/agent-local-backup-hdd.service"],
)

files(
    name="f_831df7a0c0a6",
    sources=["materia/components/agent/agent-local-backup-r2.service"],
)

files(
    name="f_be4ce65cc944",
    sources=["materia/components/agent/agent-local-backup-ssd.service"],
)

files(
    name="f_70e4ba5c7c4c",
    sources=["materia/components/agent/agent-local.container"],
)

files(
    name="f_11243700b2a0",
    sources=["materia/components/agent/agent-local.network"],
)

files(
    name="f_50a2f889ef95",
    sources=["materia/components/agent/agent-mail-stream.service"],
)

files(
    name="f_5c679a2c55a8",
    sources=["materia/components/agent/agent-media-backup-hdd.service"],
)

files(
    name="f_6a95dddc2e05",
    sources=["materia/components/agent/agent-media-backup-r2.service"],
)

files(
    name="f_7bbfd1288685",
    sources=["materia/components/agent/agent-media-backup-ssd.service"],
)

files(
    name="f_2398cb5182e6",
    sources=["materia/components/agent/agent-media.container"],
)

files(
    name="f_e1a53bea0da0",
    sources=["materia/components/agent/agent-model.container"],
)

shell_source(
    name="f_ec237586161a",
    source="materia/components/agent/agent-opencode-update.sh",
)

files(
    name="f_022561193235",
    sources=["materia/components/agent/assistant-opencode-update.service"],
)

shell_source(
    name="f_2082c8b15bca",
    source="materia/components/agent/assistant-opencode-update.sh",
)

files(
    name="f_457e19b4a742",
    sources=["materia/components/agent/assistant-opencode-update.timer"],
)

files(
    name="f_be25e62e9e1d",
    sources=["materia/components/agent/browser.container"],
)

files(
    name="f_147d47756390",
    sources=["materia/components/agent/feeds-backup-hdd.service"],
)

files(
    name="f_503085cc6129",
    sources=["materia/components/agent/feeds-backup-r2.service"],
)

files(
    name="f_75b7965cf843",
    sources=["materia/components/agent/feeds-backup-ssd.service"],
)

files(
    name="f_1027f0976103",
    sources=["materia/components/agent/profiles.toml"],
)

files(
    name="f_06bc19478917",
    sources=["materia/components/agent/source-watch.container"],
)

files(
    name="f_d5a033d34891",
    sources=["materia/components/agent/tinyfish-proxy.container"],
)

files(
    name="f_716599f2b0b3",
    sources=["materia/components/beszel/MANIFEST.toml"],
)

files(
    name="f_e273db040d26",
    sources=["materia/components/beszel/beszel-agent.container"],
)

files(
    name="f_cb1a423f32ea",
    sources=["materia/components/beszel/beszel-backup-hdd.service"],
)

files(
    name="f_fa9235d411b7",
    sources=["materia/components/beszel/beszel-backup-r2.service"],
)

files(
    name="f_c0c2fc820c62",
    sources=["materia/components/beszel/beszel-backup-ssd.service"],
)

files(
    name="f_7128fcad6d9a",
    sources=["materia/components/beszel/beszel-backup@.timer"],
)

files(
    name="f_6c678f5b7546",
    sources=["materia/components/beszel/beszel.container"],
)

files(
    name="f_0de5ed737db7",
    sources=["materia/components/beszel/beszel.network"],
)

files(
    name="f_72883f20114e",
    sources=["materia/components/beszel/profiles.toml"],
)

files(
    name="f_82138bb6a66a",
    sources=["materia/components/builder/MANIFEST.toml"],
)

files(
    name="f_8863873e3c11",
    sources=["materia/components/builder/builder.network"],
)

files(
    name="f_0e468eb41419",
    sources=["materia/components/builder/nativelink-main-ca.json"],
)

files(
    name="f_2726275f836c",
    sources=["materia/components/builder/nativelink-main.tpl"],
)

files(
    name="f_046b9d6af4db",
    sources=["materia/components/builder/nativelink-pr-ca.json"],
)

files(
    name="f_76b998c589c5",
    sources=["materia/components/builder/nativelink-pr.tpl"],
)

files(
    name="f_1c91f851fa56",
    sources=["materia/components/builder/step-ca-main.container"],
)

files(
    name="f_0e576bc0c479",
    sources=["materia/components/builder/step-ca-pr.container"],
)

files(
    name="f_7026cbef7e98",
    sources=["materia/components/gateway/Caddyfile"],
)

files(
    name="f_9e617d1a292b",
    sources=["materia/components/gateway/MANIFEST.toml"],
)

files(
    name="f_6aea2e28d307",
    sources=["materia/components/gateway/caddy-apply.service"],
)

shell_source(
    name="f_bd79825de10b",
    source="materia/components/gateway/caddy-apply.sh",
)

files(
    name="f_7281162f62cf",
    sources=["materia/components/gateway/copyparty.service"],
)

files(
    name="f_a40fa2aeb673",
    sources=["materia/components/gateway/recovery.service"],
)

files(
    name="f_27371aa3cf2b",
    sources=["materia/components/gateway/site/collage-small.jpg"],
)

files(
    name="f_dd2372640aef",
    sources=["materia/components/gateway/site/collage.jpg"],
)

files(
    name="f_10498a85975e",
    sources=["materia/components/gateway/site/favicon.ico"],
)

files(
    name="f_91707f5ee739",
    sources=["materia/components/gateway/site/fonts/work-sans-latin.woff2"],
)

files(
    name="f_613a38733f4b",
    sources=["materia/components/gateway/site/index.html"],
)

files(
    name="f_1bdf4163ff10",
    sources=["materia/components/gateway/site/style.css"],
)

files(
    name="f_ada6a3d95e66",
    sources=["materia/components/host-jobs/MANIFEST.toml"],
)

files(
    name="f_47b473a9fa8d",
    sources=["materia/components/host-jobs/github-backup-hdd.service"],
)

files(
    name="f_211b5e7cfcf3",
    sources=["materia/components/host-jobs/github-backup-r2.service"],
)

files(
    name="f_5fc2d38e2703",
    sources=["materia/components/host-jobs/github-backup-ssd.service"],
)

files(
    name="f_dd42a23ee19d",
    sources=["materia/components/host-jobs/github-capture.service"],
)

shell_source(
    name="f_b1f77f1f5d7a",
    source="materia/components/host-jobs/github-capture.sh",
)

files(
    name="f_860df19f3ba7",
    sources=["materia/components/host-jobs/github-capture.timer"],
)

files(
    name="f_27298327ab5c",
    sources=["materia/components/host-jobs/home-backup-hdd.service"],
)

files(
    name="f_ea3b09e0394c",
    sources=["materia/components/host-jobs/home-backup-r2.service"],
)

files(
    name="f_bc28500ea371",
    sources=["materia/components/host-jobs/home-backup-ssd.service"],
)

files(
    name="f_2f3a201b569b",
    sources=["materia/components/host-jobs/home-state-snapshot.service"],
)

shell_source(
    name="f_06cd6936ed45",
    source="materia/components/host-jobs/home-state-snapshot.sh",
    dependencies=[
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
    ],
)

files(
    name="f_54fa43fda437",
    sources=["materia/components/host-jobs/home-state-snapshot.timer"],
)

files(
    name="f_f0290d50fd38",
    sources=["materia/components/host-jobs/host-jobs-backup@.timer"],
)

files(
    name="f_d93b1c200403",
    sources=["materia/components/host-jobs/profiles.toml"],
)

files(
    name="f_88dcda8902e9",
    sources=["materia/components/host-jobs/state-snapshot.service"],
)

shell_source(
    name="f_c533526753b7",
    source="materia/components/host-jobs/state-snapshot.sh",
)

files(
    name="f_a7a005809f3a",
    sources=["materia/components/host-jobs/state-snapshot.timer"],
)

shell_source(
    name="f_b24e05b5b372",
    source="materia/components/host-jobs/tailscale-cli.sh",
)

files(
    name="f_0369b7a6e4c0",
    sources=["materia/components/host-jobs/tailscale-serve.service"],
)

shell_source(
    name="f_bd6ee089b857",
    source="materia/components/host-jobs/tailscale-serve.sh",
)

files(
    name="f_60c4ee0ce54b",
    sources=["materia/components/host-jobs/wallpapers-backup-hdd.service"],
)

files(
    name="f_611d1dcea31d",
    sources=["materia/components/host-jobs/wallpapers-backup-r2.service"],
)

files(
    name="f_68e790679a04",
    sources=["materia/components/host-jobs/wallpapers-backup-ssd.service"],
)

files(
    name="f_6df3c9226c3f",
    sources=["materia/components/immich/MANIFEST.toml"],
)

files(
    name="f_3195ba8bb10c",
    sources=["materia/components/immich/immich-backup@.timer"],
)

files(
    name="f_ccfa4d80d3c8",
    sources=["materia/components/immich/immich-dump.service"],
)

shell_source(
    name="f_0abb1244e795",
    source="materia/components/immich/immich-dump.sh",
)

files(
    name="f_3f425266776d",
    sources=["materia/components/immich/immich-dump.timer"],
)

files(
    name="f_699cbe339487",
    sources=["materia/components/immich/immich-machine-learning.container"],
)

files(
    name="f_6e1ad5cf56e6",
    sources=["materia/components/immich/immich-postgres.container"],
)

files(
    name="f_e9eea77b07af",
    sources=["materia/components/immich/immich-server.container"],
)

files(
    name="f_41b62ff2f1e2",
    sources=["materia/components/immich/immich-valkey.container"],
)

files(
    name="f_c4b0ee9143f0",
    sources=["materia/components/immich/immich.network"],
)

files(
    name="f_310bf55f5330",
    sources=["materia/components/immich/photos-backup-hdd.service"],
)

files(
    name="f_b776355c07a8",
    sources=["materia/components/immich/photos-backup-r2.service"],
)

files(
    name="f_fcb9b2dd3574",
    sources=["materia/components/immich/photos-backup-ssd.service"],
)

files(
    name="f_12d624393250",
    sources=["materia/components/immich/profiles.toml"],
)

files(
    name="f_0cd8924aa257",
    sources=["materia/components/nativelink/MANIFEST.toml"],
)

files(
    name="f_416bbff4a402",
    sources=["materia/components/nativelink/cas.json5"],
)

files(
    name="f_d36343012318",
    sources=["materia/components/nativelink/nativelink-cas.container"],
)

files(
    name="f_2a982b297e1b",
    sources=["materia/components/nativelink/nativelink-scheduler.container"],
)

files(
    name="f_e4be47389a02",
    sources=["materia/components/nativelink/nativelink-worker.container"],
)

files(
    name="f_1ad3f6a092ac",
    sources=["materia/components/nativelink/nativelink.network"],
)

files(
    name="f_753e1c163493",
    sources=["materia/components/nativelink/scheduler.json5"],
)

files(
    name="f_1209dff7d6d1",
    sources=["materia/components/nativelink/worker.json5"],
)

files(
    name="f_b19ad3681b77",
    sources=["materia/components/navidrome/MANIFEST.toml"],
)

files(
    name="f_19a8c1abb3c6",
    sources=["materia/components/navidrome/music-backup-hdd.service"],
)

files(
    name="f_a859a3dd8190",
    sources=["materia/components/navidrome/music-backup-r2.service"],
)

files(
    name="f_02f975f76df3",
    sources=["materia/components/navidrome/music-backup-ssd.service"],
)

files(
    name="f_693aec3107fa",
    sources=["materia/components/navidrome/navidrome-backup@.timer"],
)

files(
    name="f_bdaa77d26293",
    sources=["materia/components/navidrome/navidrome.container"],
)

files(
    name="f_5bec77f22f2f",
    sources=["materia/components/navidrome/navidrome.network"],
)

files(
    name="f_5846fc224f8c",
    sources=["materia/components/navidrome/profiles.toml"],
)

files(
    name="f_d3c2046de36b",
    sources=["materia/components/opdshelf/MANIFEST.toml"],
)

files(
    name="f_e1e41a8e6200",
    sources=["materia/components/opdshelf/books-backup-hdd.service"],
)

files(
    name="f_d2c8bc51ff03",
    sources=["materia/components/opdshelf/books-backup-r2.service"],
)

files(
    name="f_a46c3a8f36b3",
    sources=["materia/components/opdshelf/books-backup-ssd.service"],
)

files(
    name="f_eacd19dc2399",
    sources=["materia/components/opdshelf/opdshelf-backup@.timer"],
)

files(
    name="f_ca054c924558",
    sources=["materia/components/opdshelf/opdshelf.container"],
)

files(
    name="f_fdd905749596",
    sources=["materia/components/opdshelf/opdshelf.network"],
)

files(
    name="f_82865177cfac",
    sources=["materia/components/opdshelf/profiles.toml"],
)

files(
    name="f_04025c5c4a88",
    sources=["materia/components/syncthing/MANIFEST.toml"],
)

files(
    name="f_18a6822cc59e",
    sources=["materia/components/syncthing/files-backup-hdd.service"],
)

files(
    name="f_144c034a11aa",
    sources=["materia/components/syncthing/files-backup-r2.service"],
)

files(
    name="f_3171a1a4f1a4",
    sources=["materia/components/syncthing/files-backup-ssd.service"],
)

files(
    name="f_5731a113212d",
    sources=["materia/components/syncthing/profiles.toml"],
)

files(
    name="f_19eb2e95218d",
    sources=["materia/components/syncthing/syncthing-backup@.timer"],
)

files(
    name="f_aa9a71706e0d",
    sources=["materia/components/syncthing/syncthing-gui-proxy.service"],
)

files(
    name="f_c0bee70abb15",
    sources=["materia/components/syncthing/syncthing-hostcheck.container"],
)

files(
    name="f_7de21deb191a",
    sources=["materia/components/syncthing/syncthing.container"],
)

files(
    name="f_f0ec55517a24",
    sources=["materia/components/zot/MANIFEST.toml"],
)

files(
    name="f_27d62ec27c72",
    sources=["materia/components/zot/config.json"],
)

files(
    name="f_016de72016de",
    sources=["materia/components/zot/zot.container"],
)

files(
    name="f_4a4a27b69ac0",
    sources=["materia/secrets/vault.yml"],
)

files(
    name="f_a7cb4ed3b67e",
    sources=["materia/tests/agent-materia.bats"],
)

files(
    name="f_a0f68d1836fb",
    sources=["materia/tests/beszel-materia.bats"],
)

files(
    name="f_ccf5b46a7e00",
    sources=["materia/tests/builder-materia.bats"],
)

files(
    name="f_9e0c06f792d2",
    sources=["materia/tests/gateway-materia.bats"],
)

files(
    name="f_f824e7fb3e3c",
    sources=["materia/tests/host-jobs-materia.bats"],
)

files(
    name="f_f2cf12683dca",
    sources=["materia/tests/immich-materia.bats"],
)

files(
    name="f_87b1c26cdad8",
    sources=["materia/tests/nativelink-materia.bats"],
)

files(
    name="f_739638db729f",
    sources=["materia/tests/navidrome-materia.bats"],
)

files(
    name="f_cdec8dc1dbda",
    sources=["materia/tests/opdshelf-materia.bats"],
)

files(
    name="f_0115a1d2f945",
    sources=["materia/tests/repository.bats"],
)

files(
    name="f_115db971568f",
    sources=["materia/tests/syncthing-materia.bats"],
)

files(
    name="f_894c93fedf05",
    sources=["materia/tests/zot-materia.bats"],
)

files(
    name="f_427c085cadf9",
    sources=["ruff.toml"],
)

files(
    name="f_be49f7e22345",
    sources=["tinyfish_proxy/README.md"],
)

files(
    name="f_ef141625ab8b",
    sources=["tinyfish_proxy/image/Containerfile"],
)

# materia/opdshelf-materia: apps/materia/tests/opdshelf-materia.bats
test_shell_command(
    name="bats-materia-opdshelf-materia",
    command="tests/bats-target.sh apps/materia/tests/opdshelf-materia.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//apps:f_cdec8dc1dbda",  # apps/materia/tests/opdshelf-materia.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//hosts:f_53fc4e62410e",  # hosts/server/Containerfile
        "//hosts:f_c6abd4e9bbe0",  # hosts/server/rootfs/usr/share/homelab/deploy-units.txt
        "//hosts:f_a6f1061e2bc0",  # hosts/server/units/systemd/materia-update.service
        "//hosts:f_fb7885661c53",  # hosts/server/units/systemd/materia-update.timer
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//tests:f_fefe6adc95e6",  # tests/helpers-systemd.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# materia/beszel-materia: apps/materia/tests/beszel-materia.bats
test_shell_command(
    name="bats-materia-beszel-materia",
    command="tests/bats-target.sh apps/materia/tests/beszel-materia.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//apps:f_a0f68d1836fb",  # apps/materia/tests/beszel-materia.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//tests:f_fefe6adc95e6",  # tests/helpers-systemd.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# materia/nativelink-materia: apps/materia/tests/nativelink-materia.bats
test_shell_command(
    name="bats-materia-nativelink-materia",
    command="tests/bats-target.sh apps/materia/tests/nativelink-materia.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//apps:f_87b1c26cdad8",  # apps/materia/tests/nativelink-materia.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_df1a42401810",  # hosts/server/scripts/storage-layout.sh
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//infra:f_07fb201ef570",  # infra/lib/pins.env
        "//infra:f_9f569f3ca2a6",  # infra/scripts/install-ci-tools.sh
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# materia/builder-materia: apps/materia/tests/builder-materia.bats
test_shell_command(
    name="bats-materia-builder-materia",
    command="tests/bats-target.sh apps/materia/tests/builder-materia.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//apps:f_ccf5b46a7e00",  # apps/materia/tests/builder-materia.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//docs:f_fe0b2f2f514f",  # docs/secrets.md
        "//hosts:f_d94c07b25e99",  # hosts/edge/runbook.md
        "//hosts:f_ecbb9c72c417",  # hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
        "//hosts:f_70b06a0234ae",  # hosts/server/runbook.md
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# materia/navidrome-materia: apps/materia/tests/navidrome-materia.bats
test_shell_command(
    name="bats-materia-navidrome-materia",
    command="tests/bats-target.sh apps/materia/tests/navidrome-materia.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//apps:f_739638db729f",  # apps/materia/tests/navidrome-materia.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//tests:f_fefe6adc95e6",  # tests/helpers-systemd.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# materia/syncthing-materia: apps/materia/tests/syncthing-materia.bats
test_shell_command(
    name="bats-materia-syncthing-materia",
    command="tests/bats-target.sh apps/materia/tests/syncthing-materia.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//apps:f_115db971568f",  # apps/materia/tests/syncthing-materia.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//tests:f_fefe6adc95e6",  # tests/helpers-systemd.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# materia/immich-materia: apps/materia/tests/immich-materia.bats
test_shell_command(
    name="bats-materia-immich-materia",
    command="tests/bats-target.sh apps/materia/tests/immich-materia.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//apps:f_f2cf12683dca",  # apps/materia/tests/immich-materia.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//infra:f_20ad52de27a7",  # infra/scripts/quadlet-images.sh
        "//tests:f_fefe6adc95e6",  # tests/helpers-systemd.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# materia/agent-materia: apps/materia/tests/agent-materia.bats
test_shell_command(
    name="bats-materia-agent-materia",
    command="tests/bats-target.sh apps/materia/tests/agent-materia.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//apps:f_a7cb4ed3b67e",  # apps/materia/tests/agent-materia.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//hosts/server/tests:f_505acf60a375",  # hosts/server/tests/agent-egress.bats
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# materia/host-jobs-materia: apps/materia/tests/host-jobs-materia.bats
test_shell_command(
    name="bats-materia-host-jobs-materia",
    command="tests/bats-target.sh apps/materia/tests/host-jobs-materia.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//apps:f_f824e7fb3e3c",  # apps/materia/tests/host-jobs-materia.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//hosts:f_8f60b4e4727c",  # hosts/server/rootfs/usr/share/homelab/secrets.manifest
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# materia/zot-materia: apps/materia/tests/zot-materia.bats
test_shell_command(
    name="bats-materia-zot-materia",
    command="tests/bats-target.sh apps/materia/tests/zot-materia.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//apps:f_894c93fedf05",  # apps/materia/tests/zot-materia.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//infra:f_09090c9950b8",  # infra/lib/containers/policy.d/server.json
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# materia/gateway-materia: apps/materia/tests/gateway-materia.bats
test_shell_command(
    name="bats-materia-gateway-materia",
    command="tests/bats-target.sh apps/materia/tests/gateway-materia.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//apps:f_9e0c06f792d2",  # apps/materia/tests/gateway-materia.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_7026cbef7e98",  # apps/materia/components/gateway/Caddyfile
        "//apps:f_9e617d1a292b",  # apps/materia/components/gateway/MANIFEST.toml
        "//apps:f_6aea2e28d307",  # apps/materia/components/gateway/caddy-apply.service
        "//apps:f_bd79825de10b",  # apps/materia/components/gateway/caddy-apply.sh
        "//apps:f_7281162f62cf",  # apps/materia/components/gateway/copyparty.service
        "//apps:f_a40fa2aeb673",  # apps/materia/components/gateway/recovery.service
        "//apps:f_27371aa3cf2b",  # apps/materia/components/gateway/site/collage-small.jpg
        "//apps:f_dd2372640aef",  # apps/materia/components/gateway/site/collage.jpg
        "//apps:f_10498a85975e",  # apps/materia/components/gateway/site/favicon.ico
        "//apps:f_91707f5ee739",  # apps/materia/components/gateway/site/fonts/work-sans-latin.woff2
        "//apps:f_613a38733f4b",  # apps/materia/components/gateway/site/index.html
        "//apps:f_1bdf4163ff10",  # apps/materia/components/gateway/site/style.css
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)

# materia/repository: apps/materia/tests/repository.bats
test_shell_command(
    name="bats-materia-repository",
    command="tests/bats-target.sh apps/materia/tests/repository.bats",
    environment="workspace",
    cache_scope="session",
    workdir="/",
    timeout=1200,
    path_env_modify="append",
    tools=[
        "actionlint",
        "age",
        "age-keygen",
        "awk",
        "base64",
        "bash",
        "basename",
        "bats",
        "butane",
        "bzip2",
        "cat",
        "chgrp",
        "chmod",
        "chown",
        "cksum",
        "cmp",
        "comm",
        "cosign",
        "cp",
        "cpio",
        "curl",
        "cut",
        "date",
        "dd",
        "diff",
        "dirname",
        "du",
        "echo",
        "env",
        "expr",
        "file",
        "find",
        "findmnt",
        "flock",
        "fold",
        "getent",
        "git",
        "grep",
        "gzip",
        "head",
        "hostname",
        "id",
        "install",
        "join",
        "jq",
        "kill",
        "ln",
        "ls",
        "mkdir",
        "mktemp",
        "mountpoint",
        "mv",
        "nativelink",
        "nl",
        "nproc",
        "od",
        "openssl",
        "parallel",
        "paste",
        "perl",
        "ps",
        "pwd",
        "python3",
        "readlink",
        "realpath",
        "restic",
        "resticprofile",
        "rev",
        "rm",
        "rmdir",
        "sed",
        "seq",
        "sh",
        "sha1sum",
        "sha256sum",
        "sha512sum",
        "shasum",
        "shellcheck",
        "shfmt",
        "sleep",
        "sops",
        "sort",
        "stat",
        "step",
        "sync",
        "systemd-analyze",
        "tar",
        "tee",
        "test",
        "timeout",
        "tofu",
        "touch",
        "tr",
        "true",
        "umount",
        "uname",
        "uniq",
        "unshare",
        "unzip",
        "uv",
        "wc",
        "xargs",
        "xz",
        "yamllint",
    ],
    extra_env_vars=["PATH", "HOME", "TMPDIR", "BATS_LIB_DEST={chroot}/tests/vendor/bats"],
    execution_dependencies=[
        "//apps:f_0115a1d2f945",  # apps/materia/tests/repository.bats
        "//tests/vendor:bats-libs",  # managed bats assertion libraries
        "//:f_bb2f48346923",  # 3rdparty/python/BUILD
        "//:f_4e888d97502d",  # 3rdparty/python/default.lock
        "//:f_7696e9a77582",  # .python-version
        "//infra:f_30cee0e10b26",  # infra/lib/python/recovery/requirements.lock
        "//infra:f_1054936ba086",  # infra/scripts/check/pants-ownership.py
        "//:f_548f9d78f916",  # pants.toml
        "//:f_5d07e7d72637",  # pyproject.toml
        "//tests:f_b446b58bc30c",  # tests/bats-target.sh
        "//tests:f_c489376ec66a",  # tests/helpers.bash
        "//tests:f_0ebf7eb47efc",  # tests/skips.sh
        "//tests:f_4e05d3e6a225",  # tests/skips.tsv
        "//:f_8356d81e4534",  # uv.lock
        "//:f_b84333b3f528",  # .githooks/pre-push
        "//apps:f_81dc9cd070eb",  # apps/BUILD
        "//apps:f_1f0f580d51f6",  # apps/materia/MANIFEST.toml
        "//apps:f_9bf06d082df1",  # apps/materia/components/agent/MANIFEST.toml
        "//apps:f_bf5603a9f9ce",  # apps/materia/components/agent/agent-backup@.timer
        "//apps:f_b269f49b1332",  # apps/materia/components/agent/agent-collect-calendar.service
        "//apps:f_849445169643",  # apps/materia/components/agent/agent-collect-calendar.timer
        "//apps:f_945033dfa474",  # apps/materia/components/agent/agent-collect-finance.service
        "//apps:f_2fc1edc632fe",  # apps/materia/components/agent/agent-collect-finance.timer
        "//apps:f_26fc151939e3",  # apps/materia/components/agent/agent-collect-sync.service
        "//apps:f_9a167c19fbbd",  # apps/materia/components/agent/agent-collect-sync.timer
        "//apps:f_70d151af83b6",  # apps/materia/components/agent/agent-collect.network
        "//apps:f_c96e4d817547",  # apps/materia/components/agent/agent-config.container
        "//apps:f_f49141e88b1a",  # apps/materia/components/agent/agent-egress-proxy.container
        "//apps:f_34607c221a4a",  # apps/materia/components/agent/agent-egress.network
        "//apps:f_7ee78c8f0c57",  # apps/materia/components/agent/agent-egress.nft
        "//apps:f_1c288703eb21",  # apps/materia/components/agent/agent-egress.sh
        "//apps:f_d1a38ee367da",  # apps/materia/components/agent/agent-ffs.network
        "//apps:f_d098c49d4a91",  # apps/materia/components/agent/agent-local-backup-hdd.service
        "//apps:f_831df7a0c0a6",  # apps/materia/components/agent/agent-local-backup-r2.service
        "//apps:f_be4ce65cc944",  # apps/materia/components/agent/agent-local-backup-ssd.service
        "//apps:f_70e4ba5c7c4c",  # apps/materia/components/agent/agent-local.container
        "//apps:f_11243700b2a0",  # apps/materia/components/agent/agent-local.network
        "//apps:f_50a2f889ef95",  # apps/materia/components/agent/agent-mail-stream.service
        "//apps:f_5c679a2c55a8",  # apps/materia/components/agent/agent-media-backup-hdd.service
        "//apps:f_6a95dddc2e05",  # apps/materia/components/agent/agent-media-backup-r2.service
        "//apps:f_7bbfd1288685",  # apps/materia/components/agent/agent-media-backup-ssd.service
        "//apps:f_2398cb5182e6",  # apps/materia/components/agent/agent-media.container
        "//apps:f_e1a53bea0da0",  # apps/materia/components/agent/agent-model.container
        "//apps:f_ec237586161a",  # apps/materia/components/agent/agent-opencode-update.sh
        "//apps:f_022561193235",  # apps/materia/components/agent/assistant-opencode-update.service
        "//apps:f_2082c8b15bca",  # apps/materia/components/agent/assistant-opencode-update.sh
        "//apps:f_457e19b4a742",  # apps/materia/components/agent/assistant-opencode-update.timer
        "//apps:f_be25e62e9e1d",  # apps/materia/components/agent/browser.container
        "//apps:f_147d47756390",  # apps/materia/components/agent/feeds-backup-hdd.service
        "//apps:f_503085cc6129",  # apps/materia/components/agent/feeds-backup-r2.service
        "//apps:f_75b7965cf843",  # apps/materia/components/agent/feeds-backup-ssd.service
        "//apps:f_1027f0976103",  # apps/materia/components/agent/profiles.toml
        "//apps:f_06bc19478917",  # apps/materia/components/agent/source-watch.container
        "//apps:f_d5a033d34891",  # apps/materia/components/agent/tinyfish-proxy.container
        "//apps:f_716599f2b0b3",  # apps/materia/components/beszel/MANIFEST.toml
        "//apps:f_e273db040d26",  # apps/materia/components/beszel/beszel-agent.container
        "//apps:f_cb1a423f32ea",  # apps/materia/components/beszel/beszel-backup-hdd.service
        "//apps:f_fa9235d411b7",  # apps/materia/components/beszel/beszel-backup-r2.service
        "//apps:f_c0c2fc820c62",  # apps/materia/components/beszel/beszel-backup-ssd.service
        "//apps:f_7128fcad6d9a",  # apps/materia/components/beszel/beszel-backup@.timer
        "//apps:f_6c678f5b7546",  # apps/materia/components/beszel/beszel.container
        "//apps:f_0de5ed737db7",  # apps/materia/components/beszel/beszel.network
        "//apps:f_72883f20114e",  # apps/materia/components/beszel/profiles.toml
        "//apps:f_82138bb6a66a",  # apps/materia/components/builder/MANIFEST.toml
        "//apps:f_8863873e3c11",  # apps/materia/components/builder/builder.network
        "//apps:f_0e468eb41419",  # apps/materia/components/builder/nativelink-main-ca.json
        "//apps:f_2726275f836c",  # apps/materia/components/builder/nativelink-main.tpl
        "//apps:f_046b9d6af4db",  # apps/materia/components/builder/nativelink-pr-ca.json
        "//apps:f_76b998c589c5",  # apps/materia/components/builder/nativelink-pr.tpl
        "//apps:f_1c91f851fa56",  # apps/materia/components/builder/step-ca-main.container
        "//apps:f_0e576bc0c479",  # apps/materia/components/builder/step-ca-pr.container
        "//apps:f_7026cbef7e98",  # apps/materia/components/gateway/Caddyfile
        "//apps:f_9e617d1a292b",  # apps/materia/components/gateway/MANIFEST.toml
        "//apps:f_6aea2e28d307",  # apps/materia/components/gateway/caddy-apply.service
        "//apps:f_bd79825de10b",  # apps/materia/components/gateway/caddy-apply.sh
        "//apps:f_7281162f62cf",  # apps/materia/components/gateway/copyparty.service
        "//apps:f_a40fa2aeb673",  # apps/materia/components/gateway/recovery.service
        "//apps:f_27371aa3cf2b",  # apps/materia/components/gateway/site/collage-small.jpg
        "//apps:f_dd2372640aef",  # apps/materia/components/gateway/site/collage.jpg
        "//apps:f_10498a85975e",  # apps/materia/components/gateway/site/favicon.ico
        "//apps:f_91707f5ee739",  # apps/materia/components/gateway/site/fonts/work-sans-latin.woff2
        "//apps:f_613a38733f4b",  # apps/materia/components/gateway/site/index.html
        "//apps:f_1bdf4163ff10",  # apps/materia/components/gateway/site/style.css
        "//apps:f_ada6a3d95e66",  # apps/materia/components/host-jobs/MANIFEST.toml
        "//apps:f_47b473a9fa8d",  # apps/materia/components/host-jobs/github-backup-hdd.service
        "//apps:f_211b5e7cfcf3",  # apps/materia/components/host-jobs/github-backup-r2.service
        "//apps:f_5fc2d38e2703",  # apps/materia/components/host-jobs/github-backup-ssd.service
        "//apps:f_dd42a23ee19d",  # apps/materia/components/host-jobs/github-capture.service
        "//apps:f_b1f77f1f5d7a",  # apps/materia/components/host-jobs/github-capture.sh
        "//apps:f_860df19f3ba7",  # apps/materia/components/host-jobs/github-capture.timer
        "//apps:f_27298327ab5c",  # apps/materia/components/host-jobs/home-backup-hdd.service
        "//apps:f_ea3b09e0394c",  # apps/materia/components/host-jobs/home-backup-r2.service
        "//apps:f_bc28500ea371",  # apps/materia/components/host-jobs/home-backup-ssd.service
        "//apps:f_2f3a201b569b",  # apps/materia/components/host-jobs/home-state-snapshot.service
        "//apps:f_06cd6936ed45",  # apps/materia/components/host-jobs/home-state-snapshot.sh
        "//apps:f_54fa43fda437",  # apps/materia/components/host-jobs/home-state-snapshot.timer
        "//apps:f_f0290d50fd38",  # apps/materia/components/host-jobs/host-jobs-backup@.timer
        "//apps:f_d93b1c200403",  # apps/materia/components/host-jobs/profiles.toml
        "//apps:f_88dcda8902e9",  # apps/materia/components/host-jobs/state-snapshot.service
        "//apps:f_c533526753b7",  # apps/materia/components/host-jobs/state-snapshot.sh
        "//apps:f_a7a005809f3a",  # apps/materia/components/host-jobs/state-snapshot.timer
        "//apps:f_b24e05b5b372",  # apps/materia/components/host-jobs/tailscale-cli.sh
        "//apps:f_0369b7a6e4c0",  # apps/materia/components/host-jobs/tailscale-serve.service
        "//apps:f_bd6ee089b857",  # apps/materia/components/host-jobs/tailscale-serve.sh
        "//apps:f_60c4ee0ce54b",  # apps/materia/components/host-jobs/wallpapers-backup-hdd.service
        "//apps:f_611d1dcea31d",  # apps/materia/components/host-jobs/wallpapers-backup-r2.service
        "//apps:f_68e790679a04",  # apps/materia/components/host-jobs/wallpapers-backup-ssd.service
        "//apps:f_6df3c9226c3f",  # apps/materia/components/immich/MANIFEST.toml
        "//apps:f_3195ba8bb10c",  # apps/materia/components/immich/immich-backup@.timer
        "//apps:f_ccfa4d80d3c8",  # apps/materia/components/immich/immich-dump.service
        "//apps:f_0abb1244e795",  # apps/materia/components/immich/immich-dump.sh
        "//apps:f_3f425266776d",  # apps/materia/components/immich/immich-dump.timer
        "//apps:f_699cbe339487",  # apps/materia/components/immich/immich-machine-learning.container
        "//apps:f_6e1ad5cf56e6",  # apps/materia/components/immich/immich-postgres.container
        "//apps:f_e9eea77b07af",  # apps/materia/components/immich/immich-server.container
        "//apps:f_41b62ff2f1e2",  # apps/materia/components/immich/immich-valkey.container
        "//apps:f_c4b0ee9143f0",  # apps/materia/components/immich/immich.network
        "//apps:f_310bf55f5330",  # apps/materia/components/immich/photos-backup-hdd.service
        "//apps:f_b776355c07a8",  # apps/materia/components/immich/photos-backup-r2.service
        "//apps:f_fcb9b2dd3574",  # apps/materia/components/immich/photos-backup-ssd.service
        "//apps:f_12d624393250",  # apps/materia/components/immich/profiles.toml
        "//apps:f_0cd8924aa257",  # apps/materia/components/nativelink/MANIFEST.toml
        "//apps:f_416bbff4a402",  # apps/materia/components/nativelink/cas.json5
        "//apps:f_d36343012318",  # apps/materia/components/nativelink/nativelink-cas.container
        "//apps:f_2a982b297e1b",  # apps/materia/components/nativelink/nativelink-scheduler.container
        "//apps:f_e4be47389a02",  # apps/materia/components/nativelink/nativelink-worker.container
        "//apps:f_1ad3f6a092ac",  # apps/materia/components/nativelink/nativelink.network
        "//apps:f_753e1c163493",  # apps/materia/components/nativelink/scheduler.json5
        "//apps:f_1209dff7d6d1",  # apps/materia/components/nativelink/worker.json5
        "//apps:f_b19ad3681b77",  # apps/materia/components/navidrome/MANIFEST.toml
        "//apps:f_19a8c1abb3c6",  # apps/materia/components/navidrome/music-backup-hdd.service
        "//apps:f_a859a3dd8190",  # apps/materia/components/navidrome/music-backup-r2.service
        "//apps:f_02f975f76df3",  # apps/materia/components/navidrome/music-backup-ssd.service
        "//apps:f_693aec3107fa",  # apps/materia/components/navidrome/navidrome-backup@.timer
        "//apps:f_bdaa77d26293",  # apps/materia/components/navidrome/navidrome.container
        "//apps:f_5bec77f22f2f",  # apps/materia/components/navidrome/navidrome.network
        "//apps:f_5846fc224f8c",  # apps/materia/components/navidrome/profiles.toml
        "//apps:f_d3c2046de36b",  # apps/materia/components/opdshelf/MANIFEST.toml
        "//apps:f_e1e41a8e6200",  # apps/materia/components/opdshelf/books-backup-hdd.service
        "//apps:f_d2c8bc51ff03",  # apps/materia/components/opdshelf/books-backup-r2.service
        "//apps:f_a46c3a8f36b3",  # apps/materia/components/opdshelf/books-backup-ssd.service
        "//apps:f_eacd19dc2399",  # apps/materia/components/opdshelf/opdshelf-backup@.timer
        "//apps:f_ca054c924558",  # apps/materia/components/opdshelf/opdshelf.container
        "//apps:f_fdd905749596",  # apps/materia/components/opdshelf/opdshelf.network
        "//apps:f_82865177cfac",  # apps/materia/components/opdshelf/profiles.toml
        "//apps:f_04025c5c4a88",  # apps/materia/components/syncthing/MANIFEST.toml
        "//apps:f_18a6822cc59e",  # apps/materia/components/syncthing/files-backup-hdd.service
        "//apps:f_144c034a11aa",  # apps/materia/components/syncthing/files-backup-r2.service
        "//apps:f_3171a1a4f1a4",  # apps/materia/components/syncthing/files-backup-ssd.service
        "//apps:f_5731a113212d",  # apps/materia/components/syncthing/profiles.toml
        "//apps:f_19eb2e95218d",  # apps/materia/components/syncthing/syncthing-backup@.timer
        "//apps:f_aa9a71706e0d",  # apps/materia/components/syncthing/syncthing-gui-proxy.service
        "//apps:f_c0bee70abb15",  # apps/materia/components/syncthing/syncthing-hostcheck.container
        "//apps:f_7de21deb191a",  # apps/materia/components/syncthing/syncthing.container
        "//apps:f_f0ec55517a24",  # apps/materia/components/zot/MANIFEST.toml
        "//apps:f_27d62ec27c72",  # apps/materia/components/zot/config.json
        "//apps:f_016de72016de",  # apps/materia/components/zot/zot.container
        "//apps:f_4a4a27b69ac0",  # apps/materia/secrets/vault.yml
        "//infra:f_e3b40a7a881d",  # infra/scripts/materia-vault.py
        "//tests:f_fefe6adc95e6",  # tests/helpers-systemd.bash
        "//:f_b9b70bd709c6",  # tests/vendor/BUILD
    ],
)
