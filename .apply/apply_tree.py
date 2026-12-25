#!/usr/bin/env python3
import base64, gzip, json, os, pathlib, shutil, subprocess, sys
root = pathlib.Path.cwd()
encoded = b"".join(p.read_bytes() for p in sorted((root / ".apply" / "chunks").iterdir()) if p.is_file())
payload = json.loads(gzip.decompress(base64.b64decode(encoded)))
for child in root.iterdir():
    if child.name == ".git":
        continue
    if child.is_dir() and not child.is_symlink():
        shutil.rmtree(child)
    else:
        child.unlink()
for entry in payload["files"]:
    path = root / entry["path"]
    path.parent.mkdir(parents=True, exist_ok=True)
    data = base64.b64decode(entry["content"])
    if entry["mode"] == "120000":
        if path.exists() or path.is_symlink():
            path.unlink()
        os.symlink(data.decode(), path)
    else:
        path.write_bytes(data)
        path.chmod(0o755 if entry["mode"] == "100755" else 0o644)
subprocess.run(["git", "add", "-A"], check=True)
tree = subprocess.check_output(["git", "write-tree"], text=True).strip()
commit = subprocess.check_output([
    "git", "-c", "user.name=github-actions[bot]",
    "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
    "commit-tree", tree, "-m", payload["message"],
], text=True).strip()
print("seed commit", commit, "tree", tree)
subprocess.run(["git", "push", "--quiet", "--force", "origin", f"{commit}:refs/heads/state"], check=True)
print("pushed state", commit)
