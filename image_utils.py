from pathlib import Path

import cv2
import numpy as np


def read_image(
    image_path: str | Path,
    flags: int = cv2.IMREAD_COLOR,
) -> np.ndarray | None:
    """兼容中文路径读取图片。

    使用 numpy.fromfile 读取文件字节，
    再使用 cv2.imdecode 解码图片。
    """

    path = Path(image_path)

    if not path.is_file():
        return None

    try:
        file_bytes = np.fromfile(
            str(path),
            dtype=np.uint8,
        )

        if file_bytes.size == 0:
            return None

        image = cv2.imdecode(
            file_bytes,
            flags,
        )

        return image

    except (
        OSError,
        ValueError,
        cv2.error,
    ):
        return None


def write_image(
    image_path: str | Path,
    image: np.ndarray,
) -> bool:
    """兼容中文路径保存图片。"""

    if image is None or image.size == 0:
        return False

    path = Path(image_path)

    try:
        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        suffix = path.suffix.lower()

        if not suffix:
            suffix = ".png"

        # OpenCV 支持的编码后缀。
        if suffix not in {
            ".bmp",
            ".jpg",
            ".jpeg",
            ".jpe",
            ".jp2",
            ".png",
            ".webp",
            ".tif",
            ".tiff",
        }:
            suffix = ".png"

        success, encoded_image = cv2.imencode(
            suffix,
            image,
        )

        if not success:
            return False

        encoded_image.tofile(str(path))

        return True

    except (
        OSError,
        ValueError,
        cv2.error,
    ):
        return False
