from __future__ import annotations

import io
import subprocess
import tarfile
import uuid

import pytest

from ops.mp4b_production_installer import Installer


def docker(*args: str, input_data: bytes | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ("docker", *args),
        input=input_data,
        text=input_data is None,
        capture_output=True,
        check=False,
    )


def image_tar(marker: bytes) -> bytes:
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        info = tarfile.TarInfo("marker")
        info.size = len(marker)
        archive.addfile(info, io.BytesIO(marker))
    return stream.getvalue()


@pytest.fixture
def docker_images():
    version = docker("version")
    if version.returncode:
        pytest.fail(f"Docker daemon unavailable: {version.stderr}")
    names = [f"mp4b-installer-test-{uuid.uuid4().hex[:12]}-{n}" for n in ("a", "b")]
    ids: list[str] = []
    try:
        for name, marker in zip(names, (b"a", b"b")):
            result = docker("import", "-", name, input_data=image_tar(marker))
            assert result.returncode == 0, result.stderr
            ids.append(result.stdout.decode().strip())
        yield names, ids
    finally:
        for name in names:
            docker("image", "rm", "-f", name)


def real_runner(*args):
    return docker(*args[1:])


def test_real_docker_create_reuse_collision_and_missing_tag(docker_images):
    names, ids = docker_images
    installer = Installer(runner=real_runner, require_root=False)
    created = None

    try:
        created = installer.preserve_image(ids[0], "api")
        assert docker("image", "inspect", "-f", "{{.Id}}", created).stdout.strip() == ids[0]
        assert installer.preserve_image(ids[0], "api") == created

        collision = f"affiliate-platform-rollback:api-mp4b-{ids[0].removeprefix('sha256:')[:16]}"
        docker("tag", ids[1], collision)
        try:
            with pytest.raises(RuntimeError, match="collision"):
                installer.preserve_image(ids[0], "api")
        finally:
            docker("image", "rm", "-f", collision)

        missing = docker(
            "image", "inspect", "-f", "{{.Id}}", "affiliate-platform-rollback:absent-mp4b-tag"
        )
        assert missing.returncode != 0
        assert (
            "no such image" in missing.stderr.lower()
            or "no such object" in missing.stderr.lower()
        )
    finally:
        if created:
            docker("image", "rm", "-f", created)
