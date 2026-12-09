"""캐러셀 이미지로 '움직이는' 9:16 릴스를 만든다 (v2).

- 0~2.6초: 릴스 전용 훅 화면 (반짝이 + 문구가 차례로 튀어나옴)
- 이후 캐러셀 장들이 오른쪽에서 밀려 들어오고 천천히 줌인
- 상단 진행 바, 오르골 캐럴(징글벨, 퍼블릭 도메인 곡을 직접 합성) 배경음

사용법:
  python3 tools/make_reel_v2.py OUT.mp4 --pill "#주말어디가" --l1 "광화문이" --l2 "빛의 축제로" \
      --info "입장 무료 · 12/11 ~ 1/10" --cta "아이랑 가기 전에 꼭 보세요" --emoji 🎄 img2.jpg img3.jpg ...
"""
import argparse
import math
import random
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
HOOK, SLIDE, LAST, TR = 2.6, 3.0, 2.6, 0.38
NAVY, CREAM, YELLOW, INK = (51, 60, 92), (246, 239, 226), (247, 201, 72), (60, 46, 38)
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc"
FONT_B = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
EMOJI = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"


def font(path, size):
    return ImageFont.truetype(path, size, index=1)  # 1 = KR


def ease_out(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def pop(x):
    """0→1 로 가면서 살짝 튀었다 돌아오는 크기 곡선."""
    x = min(max(x, 0.0), 1.0)
    return 1 + 0.12 * math.sin(math.pi * x) * (1 - x) if x < 1 else 1.0


# ---------- 훅 화면 ----------
MAXW = W - 96 * 2


def text_layer(text, fnt, fill, pad=24, bg=None, radius=0, outline=None):
    tmp = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    # 화면 폭을 넘으면 글자 크기를 줄여서 맞춘다
    while tmp.textbbox((0, 0), text, font=fnt)[2] + pad * 2 > MAXW and fnt.size > 30:
        fnt = fnt.font_variant(size=fnt.size - 4)
    l, t, r, b = tmp.textbbox((0, 0), text, font=fnt)
    w, h = r - l + pad * 2, b - t + pad * 2
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if bg or outline:
        d.rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=bg, outline=outline, width=4 if outline else 0)
    d.text((pad - l, pad - t), text, font=fnt, fill=fill)
    return im


def emoji_layer(ch, size):
    f = ImageFont.truetype(EMOJI, 109)
    im = Image.new("RGBA", (140, 140), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((8, 8), ch, font=f, embedded_color=True)
    im = im.crop(im.getbbox())
    k = size / max(im.width, im.height)  # 세로로 긴 이모지도 같은 상자 안에
    return im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)


def sparkle(d, x, y, r, a):
    c = (255, 236, 170, int(255 * a))
    d.polygon([(x, y - r), (x + r * 0.22, y - r * 0.22), (x + r, y), (x + r * 0.22, y + r * 0.22),
               (x, y + r), (x - r * 0.22, y + r * 0.22), (x - r, y), (x - r * 0.22, y - r * 0.22)], fill=c)


class Hook:
    def __init__(self, a):
        self.layers = [
            (text_layer(a.pill, font(FONT_B, 46), INK, pad=26, bg=(255, 250, 240), radius=48), 470, 0.05),
            (text_layer(a.l1, font(FONT, 150), (255, 250, 240), pad=10), 590, 0.20),
            (self._highlight(a.l2), 790, 0.42),
            (text_layer(a.info, font(FONT_B, 58), INK, pad=30, bg=YELLOW, radius=24), 1030, 0.75),
            (text_layer(a.cta, font(FONT_B, 54), (225, 228, 240), pad=6), 1190, 1.05),
        ]
        self.emoji = emoji_layer(a.emoji, 230) if a.emoji else None
        rnd = random.Random(7)
        self.stars = []
        while len(self.stars) < 26:  # 글자 영역(가운데 띠)은 피해서 뿌린다
            x, y = rnd.randint(60, W - 60), rnd.randint(140, H - 200)
            if 430 < y < 1290:
                continue
            self.stars.append((x, y, rnd.randint(10, 26), rnd.random() * 6.28))

    @staticmethod
    def _highlight(text):
        t = text_layer(text, font(FONT, 150), (255, 250, 240), pad=10)
        im = Image.new("RGBA", t.size, (0, 0, 0, 0))
        ImageDraw.Draw(im).rectangle((0, int(t.height * 0.55), t.width, t.height - 6), fill=YELLOW + (255,))
        im.alpha_composite(t)
        return im

    def frame(self, t):
        im = Image.new("RGBA", (W, H), NAVY + (255,))
        d = ImageDraw.Draw(im)
        for x, y, r, ph in self.stars:
            a = 0.25 + 0.75 * (0.5 + 0.5 * math.sin(t * 5 + ph))
            sparkle(d, x, y, r * (0.7 + 0.3 * a), a * 0.8)
        for layer, y, start in self.layers:
            p = (t - start) / 0.32
            if p <= 0:
                continue
            s = (0.6 + 0.4 * ease_out(p)) * pop(p)
            lw, lh = max(1, int(layer.width * s)), max(1, int(layer.height * s))
            L = layer.resize((lw, lh), Image.BILINEAR)
            if p < 1:
                L.putalpha(L.getchannel("A").point(lambda v: int(v * ease_out(p))))
            x = 96 + (layer.width - lw) // 2
            im.alpha_composite(L, (x, y + (layer.height - lh) // 2))
        if self.emoji and t > 1.3:
            p = ease_out((t - 1.3) / 0.4)
            bob = int(12 * math.sin(t * 6))
            E = self.emoji.resize((max(1, int(self.emoji.width * p)), max(1, int(self.emoji.height * p))))
            im.alpha_composite(E, (W - 120 - E.width, 1460 + bob + (self.emoji.height - E.height)))
        return im.convert("RGB")


# ---------- 캐러셀 장 ----------
def pad_vertical(path):
    img = Image.open(path).convert("RGB")
    img = img.resize((W, round(img.height * W / img.width)), Image.LANCZOS)
    y = (H - img.height) // 2
    c = Image.new("RGB", (W, H))
    c.paste(img.crop((0, 0, W, 1)).resize((W, y)), (0, 0))
    c.paste(img.crop((0, img.height - 1, W, img.height)).resize((W, H - y - img.height)), (0, y + img.height))
    c.paste(img, (0, y))
    return c


def zoomed(img, p):
    z = 1 + 0.035 * p
    w, h = int(W * z), int(H * z)
    big = img.resize((w, h), Image.BILINEAR)
    x, y = (w - W) // 2, (h - H) // 2
    return big.crop((x, y, x + W, y + H))


def progress(im, frac):
    d = ImageDraw.Draw(im, "RGBA")
    x0, x1, y = 60, W - 60, 40
    d.rounded_rectangle((x0, y, x1, y + 10), radius=5, fill=(255, 255, 255, 110))
    d.rounded_rectangle((x0, y, x0 + max(10, int((x1 - x0) * frac)), y + 10), radius=5, fill=YELLOW + (255,))


# ---------- 오르골 징글벨 ----------
NOTE = {"C": -9, "D": -7, "E": -5, "F": -4, "G": -2, "A": 0, "B": 2}


def hz(n, octave):
    return 440 * 2 ** ((NOTE[n] + 12 * (octave - 4)) / 12)


MELODY = ("E1 E1 E2 E1 E1 E2 E1 G1 C1.5 D.5 E4 F1 F1 F1.5 F.5 F1 E1 E1 E.5 E.5 E1 D1 D1 E1 D2 G2 "
          "E1 E1 E2 E1 E1 E2 E1 G1 C1.5 D.5 E4 F1 F1 F1.5 F.5 F1 E1 E1 E.5 E.5 G1 G1 F1 D1 C4")
BASS = "C C C C F C D G C C C C F C G C"


def music(seconds, path, bpm=150, sr=44100):
    beat = 60 / bpm
    out = np.zeros(int(sr * (seconds + 2)))

    def note(f, start, dur, vol, decay):
        n = int(sr * min(dur + 1.2, 3))
        t = np.arange(n) / sr
        env = np.exp(-decay * t) * np.minimum(1, t / 0.004)
        wave_ = np.sin(2 * np.pi * f * t) + 0.35 * np.sin(4 * np.pi * f * t) + 0.12 * np.sin(6 * np.pi * f * t)
        s = int(start * sr)
        if s >= len(out):
            return
        e = min(len(out), s + n)
        out[s:e] += vol * (wave_ * env)[: e - s]

    t = 0.0
    for tok in MELODY.split():
        d = float(tok[1:])
        note(hz(tok[0], 6), t, d * beat, 0.22, 3.2)
        t += d * beat
    for i, n in enumerate(BASS.split()):
        note(hz(n, 4), i * 4 * beat, 4 * beat, 0.16, 1.6)
        note(hz(n, 5) * 1.5 if n in "CF" else hz(n, 5), i * 4 * beat + 2 * beat, 2 * beat, 0.06, 2.5)
    out = out[: int(sr * seconds)]
    fade = int(sr * 1.2)
    out[-fade:] *= np.linspace(1, 0, fade)
    out = out / np.max(np.abs(out)) * 0.6
    pcm = (out * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("images", nargs="+")
    for k in ("pill", "l1", "l2", "info", "cta", "emoji"):
        ap.add_argument(f"--{k}", default="")
    a = ap.parse_args()

    hook = Hook(a)
    slides = [pad_vertical(p) for p in a.images]
    durs = [HOOK] + [SLIDE] * (len(slides) - 1) + [LAST]
    total = sum(durs)
    starts = np.cumsum([0] + durs[:-1])

    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "m.wav"
        music(total, wav)
        ff = subprocess.Popen(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest",
             "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)

        def seg_frame(i, lt):
            if i == 0:
                return hook.frame(lt)
            return zoomed(slides[i - 1], lt / durs[i])

        for f in range(int(total * FPS)):
            t = f / FPS
            i = int(np.searchsorted(starts, t, side="right") - 1)
            lt = t - starts[i]
            cur = seg_frame(i, lt)
            if i > 0 and lt < TR:  # 오른쪽에서 밀려 들어오는 전환
                p = ease_out(lt / TR)
                prev = seg_frame(i - 1, starts[i] - starts[i - 1] + lt)
                frame = Image.new("RGB", (W, H))
                frame.paste(prev, (int(-W * 0.35 * p), 0))
                frame.paste(cur, (int(W * (1 - p)), 0))
                cur = frame
            progress(cur, t / total)
            ff.stdin.write(cur.tobytes())
        ff.stdin.close()
        ff.wait()
    print(a.out, f"{total:.1f}s")


if __name__ == "__main__":
    main()
