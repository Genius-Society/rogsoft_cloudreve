import os
import re
import gzip
import json
import hashlib
import tarfile
import argparse
import subprocess
import urllib.request
from pathlib import Path


def latest_release(repo, gh_token: str | None = None):
    headers = {"Accept": "application/vnd.github+json"}
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"

    response = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/releases/latest", headers=headers
    )
    with urllib.request.urlopen(response) as json_resp:
        data: dict = json.load(json_resp)

    ver = data["tag_name"]
    return ver, f"https://github.com/{repo}/releases/download/{ver}"


def remote_sha256(ver: str, url: str):
    txt = urllib.request.urlopen(f"{url}/checksums.txt").read().decode()
    return re.search(
        rf"^([a-f0-9]{{64}})\s+cloudreve_{ver}_linux_arm64\.tar\.gz$",
        txt,
        re.M,
    ).group(1)


def local_sha256(fpath: str):
    h = hashlib.sha256()
    with Path(fpath).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)

    return h.hexdigest()


def verify(fpath: str, sha256: str):
    print("\n校验 SHA256 ...")
    if local_sha256(fpath) != sha256:
        raise RuntimeError("SHA256 校验失败，文件可能被篡改")

    print("SHA256 校验通过")


def download(ver: str, url: str, dld_to: str, sha256: str):
    dld_file = Path(dld_to)
    if dld_file.exists() and local_sha256(dld_file) == sha256:
        print("本地文件已存在且校验通过，跳过下载")
        return dld_to

    print("正在下载 ...")
    os.makedirs(os.path.dirname(dld_to), exist_ok=True)
    urllib.request.urlretrieve(
        f"{url}/cloudreve_{ver}_linux_arm64.tar.gz",
        dld_file,
        reporthook=lambda b, bsize, tsize: print(
            f"\r{b * bsize / 1024 / 1024:.1f} MB / {tsize / 1024 / 1024:.1f} MB",
            end="",
            flush=True,
        ),
    )
    verify(dld_to, sha256)
    return dld_to


def extract(fpath: str, extracto: str):
    extract_dir = Path(extracto)
    extract_dir.mkdir(exist_ok=True)
    with tarfile.open(Path(fpath), "r:gz") as tar:
        tar.extractall(extract_dir)

    print(f"解压完成，文件位于 {extract_dir.absolute()}")


def rm_cr():
    if os.name == "nt":
        print("CRLF 转 LF")
        subprocess.run(
            [
                "bash",
                "-c",
                r"find './' -type f -name '*.sh' -exec sed -i 's/\r$//' {} \;",
            ],
            check=True,
        )


def pack(module_name: str):
    print("打包中...")
    output = f"{module_name}.tar.gz"
    root = Path(module_name)
    paths = sorted((root, *root.rglob("*")), key=lambda path: path.as_posix())
    with open(output, "wb") as output_file:
        with gzip.GzipFile(
            filename="", mode="wb", fileobj=output_file, mtime=0
        ) as gzip_file:
            with tarfile.open(
                fileobj=gzip_file, mode="w", format=tarfile.GNU_FORMAT
            ) as archive:
                for path in paths:
                    info = archive.gettarinfo(str(path), arcname=path.as_posix())
                    info.mtime = 0
                    info.uid = 0
                    info.gid = 0
                    info.uname = ""
                    info.gname = ""
                    if info.isfile():
                        with path.open("rb") as file:
                            archive.addfile(info, file)
                    else:
                        archive.addfile(info)

    print(f"打包完成, 输出 {output}")
    return f"./{output}"


def build(
    proj_name="cloudreve",
    repo_name="cloudreve/cloudreve",
    gh_token: str | None = None,
):
    try:
        ver, url = latest_release(repo_name, gh_token)
        sha256 = remote_sha256(ver, url)
        tar = download(ver, url, f"./__pycache__/{sha256}.tar.gz", sha256)
        extract(tar, "./__pycache__")
        os.makedirs(f"./{proj_name}/bin", exist_ok=True)
        dst = f"./{proj_name}/bin/{proj_name}"
        dst_path = Path(dst)
        if dst_path.exists():
            dst_path.unlink()

        os.rename(f"./__pycache__/{proj_name}", dst)
        with open(f"./{proj_name}/version", "w", encoding="utf-8") as f:
            f.write(ver)

        rm_cr()
        pack(proj_name)

    except Exception as e:
        print(f"组建出错: {e}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the Cloudreve plugin package")
    parser.add_argument(
        "--gh-token",
        "--gh_token",
        dest="gh_token",
        default=None,
        help="Optional GitHub token for authenticated API requests",
    )
    args = parser.parse_args()
    build(gh_token=args.gh_token)
