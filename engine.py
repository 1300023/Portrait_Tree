"""One local worker for the lifetime of the window. No web server or cloud API."""

import base64
from concurrent.futures import ThreadPoolExecutor
import json
import struct
import sys
from threading import Lock
import traceback

import numpy as np
from portrait import (
    ROOT,
    Settings,
    InputError,
    decode,
    analyse,
    field,
    thumbnail,
    portrait_crop,
)
from geometry import vector, triangulate, three_mf
from multiview import MAX_VIEWS, read_view, with_views
from editing import edit_photo, edit_preview
from print_preview import simulate


def encoded(b):
    return base64.b64encode(b).decode("ascii")


class Session:
    def __init__(self):
        self.raw = None
        self.photo = None
        self.crop = None
        self.remove = True
        self.framing = {}
        self.views = []
        self.combined = None
        self._alternate = None
        self._analysis_lock = Lock()

    def _photo(self, raw, crop, remove):
        if raw is not self.raw:
            return analyse(raw, crop, remove)
        if crop == self.crop and remove == self.remove:
            return self.photo
        # A silhouette and a framed ornament may have different auto-crops.
        # Keep one alternate analysis for the comparison and its exports.
        with self._analysis_lock:
            key = (crop, remove)
            if self._alternate is None or self._alternate[0] != key:
                self._alternate = (key, analyse(raw, crop, remove))
            return self._alternate[1]

    def _variants(self, q):
        # The UI sends one pair at a time. Bound peak mesh memory, return
        # partial results promptly and allow cancelling between pairs.
        variants = q.get("variants")
        if not isinstance(variants, list) or not 1 <= len(variants) <= 2:
            raise InputError("Передайте один или два варианта для сравнения.")

        def render(settings):
            try:
                return self.request(
                    dict(q, cmd="variant", view="model", settings=settings)
                )
            except InputError as exc:
                return {"error": str(exc)}
            except Exception:
                traceback.print_exc(file=sys.stderr)
                return {
                    "error": "Не удалось построить вариант. Проверьте кадр и размеры."
                }

        with ThreadPoolExecutor(max_workers=2) as pool:
            return {"variants": list(pool.map(render, variants))}

    def request(self, q):
        cmd = q["cmd"]
        if cmd == "variants":
            return self._variants(q)
        res = {}
        cfg = Settings(**q.get("settings", {}))
        crop = q.get("crop")
        # A physical cutout always needs an isolated subject. Restore the user's
        # photo-background preference when switching back to a solid plate.
        remove = not cfg.backing or bool(q.get("remove", True))
        fresh = cmd in ("demo", "open", "drop")
        if fresh:
            if cmd == "demo":
                data = (ROOT / "assets" / "portrait.png").read_bytes()
            else:
                data = base64.b64decode(q["data"])
            raw = decode(data)
            res["source"] = encoded(thumbnail(raw))
        else:
            raw = self.raw
        if raw is None:
            raise InputError("Сначала выберите фото.")
        framing = self.framing if raw is self.raw else {}
        hint = ""
        if q.get("auto"):
            family = "silhouette" if cfg.shape == "silhouette" else "circle"
            if family not in framing:
                with self._analysis_lock:
                    if family not in framing:
                        framing[family] = portrait_crop(raw, family)
            crop, count = framing[family]
            if crop is None:
                hint = "Автокадр не нашёл лицо. Выберите кадр вручную."
            elif count > 1:
                hint = (
                    "Выбрано самое крупное лицо. Сменить его можно через «Кадрировать»."
                )
        photo = self._photo(raw, crop, remove)
        original = photo
        views = [] if fresh else self.views.copy()
        strength = int(np.clip(q.get("viewStrength", 80), 0, 100))
        if cmd == "rmView":
            index = int(q["index"])
            if 0 <= index < len(views):
                del views[index]
        messages = []
        if cmd == "views":
            if photo.sculpt is None:
                raise InputError(
                    "Сначала выберите основной кадр с хорошо видимым лицом."
                )
            for item in q.get("angleFiles", []):
                if len(views) >= MAX_VIEWS:
                    messages.append("Можно добавить до четырёх ракурсов.")
                    break
                try:
                    candidate = read_view(item)
                    if any(np.array_equal(candidate.points, v.points) for v in views):
                        raise InputError("Этот снимок уже есть.")
                    _, stats = with_views(photo, [candidate], 0)
                    if "error" in stats[0]:
                        raise InputError(stats[0]["error"])
                    views.append(candidate)
                except InputError as e:
                    messages.append(item["name"] + " — " + str(e))
        # Reuse the fitted surface until a crop, source or angle changes.
        blend = 0 if cfg.style == "classic" else strength
        key = (id(original), tuple(id(v) for v in views), blend)
        if self.combined and self.combined[0] == key:
            _, photo, stats = self.combined
        else:
            photo, stats = with_views(original, views, blend)
        combined = (key, photo, stats)
        photo = edit_photo(photo, raw, crop, [] if fresh else q.get("strokes", []), cfg)
        target = int(np.clip(cfg.height / 0.11, 720, 1280))
        if cmd in ("3mf", "svg", "layers"):
            if cmd == "3mf":
                # Keep the sampling pitch around 0.11 mm for typical ornaments.
                f = field(photo, cfg, target=target)
                data = three_mf(triangulate(f))
            else:
                data = vector(field(photo, cfg, 1430), cmd == "layers").data
            return {"output": encoded(data)}
        if q.get("view") == "edit":
            img, frame = edit_preview(photo, raw, crop, cfg, q.get("maskMode", False))
            res.update(editorImage=encoded(img), editFrame=frame)
        elif q.get("view") == "vector":
            f = field(photo, cfg, 1430)
            svg = vector(f, q.get("layers", False))
            res.update(
                svg=encoded(svg.data),
                dims=[svg.width, cfg.height, cfg.base + cfg.relief],
            )
        else:
            if q.get("view") == "print":
                f = field(photo, cfg, target)
                m, risks, info = simulate(
                    f, q.get("nozzle", 0.4), q.get("layer", 0.12), q.get("firstLayer")
                )
                res.update(simulation=info, risks=encoded(risks))
            else:
                f = field(photo, cfg, 585)
                m = triangulate(f, preview=True)
            xyz = m.xyz.astype("<f4")
            vertices = np.column_stack((xyz, m.ao))
            res.update(
                vertices=encoded(vertices),
                faces=encoded(m.triangles.astype("<u4")),
                top=m.top,
                rim=m.rim,
                dims=xyz.max(axis=0).tolist(),
            )
        res["usedViews"] = sum(1 for stat in stats if "angle" in stat) if blend else 0
        if q.get("view") != "edit" and f.label is not None:
            res["letterWarning"] = f.label.warning
            res["letterHeight"] = round(f.label.height, 2)
        mesh = photo.sculpt is not None
        if not hint and not mesh and cfg.style != "classic" and photo.face is not None:
            hint = "Контуры лица определены неточно. Используется общая карта глубины."
        res.update(warning=hint or photo.warning, activeCrop=crop, mesh=mesh)
        if cmd == "variant":
            return res
        # Commit only successful editor requests. A comparison must never
        # replace the active portrait, crop, strokes or fitted surface.
        if raw is not self.raw:
            self._alternate = None
        elif original is not self.photo:
            self._alternate = ((self.crop, self.remove), self.photo)
        self.raw, self.photo, self.remove, self.crop = raw, original, remove, crop
        self.views, self.combined, self.framing = views, combined, framing
        res["references"] = [
            dict(name=v.name, thumb=v.thumb, **stat) for v, stat in zip(views, stats)
        ]
        res["viewMessages"] = messages
        return res


if __name__ == "__main__":
    session = Session()
    for line in sys.stdin.buffer:
        try:
            result = session.request(json.loads(line))
        except InputError as exc:
            result = {"error": str(exc)}
        except Exception:
            traceback.print_exc(file=sys.stderr)
            result = {
                "error": "Не удалось построить модель. Попробуйте выбрать другой кадр или размер."
            }
        packet = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
        sys.stdout.buffer.write(struct.pack(">I", len(packet)) + packet)
        sys.stdout.buffer.flush()
        del packet, result, line
