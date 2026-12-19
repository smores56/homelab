files(name="f_9b8dfdff736c", sources=["BUILD"])
experimental_workspace_environment(name="workspace")

# Pants remote execution is opt-in per invocation (`--remote-execution`);
# the fallbacks keep local, fork and retry runs on the same targets.
remote_environment(
    name="remote_hermetic",
    platform="linux_x86_64",
    fallback_environment="__local__",
    extra_platform_properties=["OSFamily=linux", "cpu_count=4", "memory_kb=8388608", "disk_kb=52428800", "container-image="],
)

# Checked-in root Pants target graph; edit alongside the files it owns.

files(name="f_d4df36a9401a", sources=[".containerignore"])
files(name="f_05a721ebe3ba", sources=[".dockerignore"])
files(name="f_626a747c8694", sources=[".editorconfig"])
files(name="f_b84333b3f528", sources=[".githooks/pre-push"])
files(name="f_78888e4485f5", sources=[".github/actions/install-ci-tools/action.yml"])
files(name="f_4f5abc207083", sources=[".github/actions/sign-image/action.yml"])
files(name="f_899ce9c202bf", sources=[".github/workflows/ci.yml"])
files(name="f_ba8b096ea8da", sources=[".github/workflows/classify-push.yml"])
files(name="f_0d24233206fb", sources=[".github/workflows/nightly.yml"])
files(name="f_7b571549897b", sources=[".github/workflows/pins-watch-laptop.yml"])
files(name="f_e6a916948e42", sources=[".github/workflows/publish-bootc.yml"])
files(name="f_09ac6db8997d", sources=[".github/workflows/publish-edge-image.yml"])
files(name="f_9b7985dfd894", sources=[".github/workflows/publish-image.yml"])
files(name="f_dd98a2f2cf17", sources=[".github/workflows/publish-images.yml"])
files(name="f_662d69c287d6", sources=[".github/workflows/publish-laptop-image.yml"])
files(name="f_61980030f4fb", sources=[".github/workflows/publish-laptop-sysext.yml"])
files(name="f_4c2352a1f616", sources=[".github/workflows/publish-server-image.yml"])
files(name="f_e2f34fdeee94", sources=[".github/workflows/publish-sysext.yml"])
files(name="f_bca123bf01bb", sources=[".github/workflows/publish-tang-image.yml"])
files(name="f_c8e258a80483", sources=[".github/workflows/reboot-report.yml"])
files(name="f_5cce618bf0cd", sources=[".github/workflows/tofu-apply.yml"])
files(name="f_1079f9d98c9e", sources=[".github/workflows/tofu-drift.yml"])
files(name="f_3056d5af3b10", sources=[".github/workflows/tofu-plan-pr.yml"])
files(name="f_85f0b39a96d3", sources=[".github/workflows/user.yml"])
files(name="f_7d28aba57162", sources=[".github/workflows/verify-fleet.yml"])
files(name="f_a5cc2925ca82", sources=[".gitignore"])
files(name="f_7696e9a77582", sources=[".python-version"])
files(name="f_2e55944d2d4f", sources=[".sops.yaml"])
files(name="f_0c4b5c69e1a9", sources=[".yamllint.yaml"])
files(name="f_bb2f48346923", sources=["3rdparty/python/BUILD"])
files(name="f_4e888d97502d", sources=["3rdparty/python/default.lock"])
files(name="f_37dd68363fc1", sources=["AGENTS.md"])
files(name="f_abe895765c4c", sources=["CODEOWNERS"])
files(name="f_8ec9a00bfd09", sources=["README.md"])
files(name="f_2478158a831c", sources=["infra/lib/python/BUILD"])
files(name="f_39d51a65d332", sources=["mise.lock"])
files(name="f_d397dc3c914f", sources=["mise.toml"])
files(name="f_548f9d78f916", sources=["pants.toml"])
files(name="f_5d07e7d72637", sources=["pyproject.toml"])
files(name="f_3dc59f828db9", sources=["secrets/boot.json"])
files(name="f_3e8890291ea3", sources=["secrets/cloudflare.json"])
files(name="f_d7e43a5ca1b1", sources=["secrets/index.json"])
files(name="f_af8693669c13", sources=["tests/fixtures/imap/BUILD"])
files(name="f_b9b70bd709c6", sources=["tests/vendor/BUILD"])
files(name="f_8356d81e4534", sources=["uv.lock"])
