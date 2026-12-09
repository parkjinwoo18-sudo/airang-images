"""캐러셀 이미지(1080x1350)로 9:16 릴스 영상(1080x1920 MP4)을 만든다.

사용법: python3 tools/make_reel.py 출력.mp4 이미지1.jpg 이미지2.jpg ...
- 각 장을 슬라이드 배경색으로 위아래를 채워 9:16으로 맞춘다.
- 첫 장 2.2초, 나머지 3.6초, 장 사이 0.35초 크로스페이드, 살짝 줌인.
- 무음 오디오 트랙을 넣는다(업로드 호환용).
"""
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

W, H = 1080, 1920
FIRST, REST, FADE, FPS = 2.2, 3.6, 0.35, 30


def pad_to_vertical(src: Path, dst: Path) -> None:
    img = Image.open(src).convert("RGB")
    img = img.resize((W, round(img.height * W / img.width)), Image.LANCZOS)
    # 위·아래 가장자리 한 줄을 늘려서 이음새 없이 채운다
    y = (H - img.height) // 2
    canvas = Image.new("RGB", (W, H))
    canvas.paste(img.crop((0, 0, W, 1)).resize((W, y)), (0, 0))
    rest = H - y - img.height
    canvas.paste(img.crop((0, img.height - 1, W, img.height)).resize((W, rest)), (0, y + img.height))
    canvas.paste(img, (0, y))
    canvas.save(dst, quality=95)


def main() -> None:
    out = Path(sys.argv[1])
    srcs = [Path(p) for p in sys.argv[2:]]
    with tempfile.TemporaryDirectory() as td:
        frames = []
        for i, s in enumerate(srcs):
            f = Path(td) / f"f{i}.jpg"
            pad_to_vertical(s, f)
            frames.append(f)
        durs = [FIRST] + [REST] * (len(frames) - 1)
        args = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
        for f, d in zip(frames, durs):
            args += ["-loop", "1", "-t", f"{d + FADE:.2f}", "-i", str(f)]
        args += ["-f", "lavfi", "-t", "60", "-i", "anullsrc=r=44100:cl=stereo"]
        fc = []
        for i, d in enumerate(durs):
            n = int((d + FADE) * FPS)
            fc.append(
                f"[{i}:v]scale=2160:3840,zoompan=z='1+0.03*on/{n}':x='iw/2-(iw/zoom/2)':"
                f"y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={FPS},setsar=1,format=yuv420p[v{i}]"
            )
        prev, offset = "v0", 0.0
        for i in range(1, len(durs)):
            offset += durs[i - 1]
            fc.append(f"[{prev}][v{i}]xfade=transition=fade:duration={FADE}:offset={offset:.2f}[x{i}]")
            prev = f"x{i}"
        total = sum(durs) + FADE
        args += [
            "-filter_complex", ";".join(fc),
            "-map", f"[{prev}]", "-map", f"{len(frames)}:a",
            "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart", str(out),
        ]
        subprocess.run(args, check=True)
    print(out, f"{total:.1f}s")


if __name__ == "__main__":
    main()
