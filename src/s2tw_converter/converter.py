from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from functools import lru_cache
from importlib.resources import files
import re

try:
    from opencc import OpenCC
except Exception as exc:  # pragma: no cover - dependency is required at runtime
    OpenCC = None
    OPENCC_IMPORT_ERROR = exc
else:
    OPENCC_IMPORT_ERROR = None


PACKAGE_REPLACEMENTS = Path(__file__).with_name("custom_replacements.tsv")
DEFAULT_ENCODINGS = ("utf-8-sig", "utf-8", "utf-16", "cp950", "big5", "gb18030")
DEFAULT_EXTENSIONS = (".txt", ".md")
OUTPUT_SUFFIX = "_zyTw"
WESTERN_TO_EAST_ASIAN_QUOTES = str.maketrans({
    "“": "「",
    "”": "」",
    "‘": "『",
    "’": "』",
})


def normalize_quotes(text: str) -> str:
    """只處理可讀文字的引號，不重跑字形或詞彙轉換。"""
    if not any(quote in text for quote in '“”‘’"\''):
        return text
    text = ''.join(
        char if char == '’' and i and i + 1 < len(text)
        and text[i - 1].isascii() and text[i - 1].isalpha()
        and text[i + 1].isascii() and text[i + 1].isalpha()
        else char.translate(WESTERN_TO_EAST_ASIAN_QUOTES)
        for i, char in enumerate(text)
    )
    for quote, left, right in [('"', '「', '」'), ("'", '『', '』')]:
        pattern = re.compile(r'(?<![A-Za-z0-9_\\])' + quote + r'([^' + quote + r'\r\n]*)' + quote + r'(?![A-Za-z0-9_])')

        def replace(match):
            body = match[1]
            end = text.find('\n', match.end())
            line = text[text.rfind('\n', 0, match.start()) + 1:end if end >= 0 else len(text)]
            # 不猜程式／標記與不成對直引號；純標點對話仍可判定。
            if re.search(r'[<>\[\]{}=`]|\b[A-Za-z_]\w*\s*\(', line) or not (
                re.search(r'[\u3400-\u9fff]', body)
                or body.strip() and re.fullmatch(r'[\s?？!！.…—，、：；~～]+', body)
            ):
                return match[0]
            return left + body + right

        text = pattern.sub(replace, text)
    return text


@lru_cache(maxsize=2)
def simplified_pattern(include_japanese: bool = False) -> re.Pattern[str]:
    """偵測明確簡體與指定正規化字，保留正體歧義及日文兼用的國／会。"""
    dictionary = files("opencc").joinpath("dictionary")
    def pairs(name):
        return [line.split("\t", 1) for line in dictionary.joinpath(name).read_text(encoding="utf-8").splitlines() if "\t" in line]
    mappings = pairs("STCharacters.txt")
    traditional = set("".join(target for _, target in mappings + pairs("TWVariants.txt")))
    characters = {source for source, _ in mappings if len(source) == 1} - traditional - set("机雇肴洒霉昵晒庄祢疱恒并虱葱疴叁")
    # 讓先偵測再轉換的呼叫端也套用指定的「艹→草」正規化。
    characters.add("艹")
    if not include_japanese:
        characters -= set("国会")
    # 「么」亦為臺灣正體；只以明確的疑問／指示詞組觸發。
    characters.discard("双")
    characters.discard("儿")
    characters.discard("体")
    characters.discard("尽")
    characters.discard("凛")
    characters.discard("叶")
    characters.discard("冲")
    return re.compile("[" + re.escape("".join(sorted(characters))) + "]|冲(?!方丁)|(?<!夕鷺)叶|(?<!雨宮処)凛|(?<!理不)尽|尽(?!な孫の手)|(?<!楊)双|双(?!福)|(?<!林凡)儿|(?<!林玉)体|[什怎这]么|這么(?!子)|多么(?!蛾子)|那么(?!蛾子|妹(?!妹))")


def load_replacements(paths: Iterable[Path | str] | None = None) -> tuple[tuple[str, str], ...]:
    replacements: dict[str, str] = {}
    candidates = [PACKAGE_REPLACEMENTS]
    if paths:
        candidates.extend(Path(path) for path in paths)

    for path in candidates:
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8") as handle:
            for raw_line in handle:
                line = raw_line.strip()
                if not line or line.startswith("#") or "\t" not in line:
                    continue
                source, target = line.split("\t", 1)
                source = source.strip()
                target = target.strip().split()[0] if target.strip() else ""
                if source and target:
                    replacements[source] = target
    # Apply character defaults before phrase exceptions; keep longer phrases first.
    return tuple(sorted(replacements.items(), key=lambda item: (len(item[0]) != 1, -len(item[0]))))


@dataclass
class Converter:
    replacement_paths: tuple[Path, ...] = ()
    convert_quotes: bool = True

    def __post_init__(self) -> None:
        self._replacements = load_replacements(self.replacement_paths)
        self._converter = self._new_opencc()

    def convert(self, text: str | None) -> str | None:
        if not text:
            return text
        converted = self._apply_replacements(text)
        # 保留來源的副詞邊界，避免「牛只」詞條吞掉「白牛＋只剩」。
        parts = re.split(r"((?<![一二三四五六七八九十百千萬万億亿兩两幾几多數数\d])只剩)", converted)
        converted = "".join(part if i % 2 else self._converter.convert(part) for i, part in enumerate(parts))
        converted = self._apply_replacements(converted)
        # 「么兒」詞條不可覆蓋「這麼／那麼＋兒臣／兒戲／兒童」的跨詞邊界。
        converted = re.sub(r"([那這怎什])么(?=兒(?:臣|戲|童|子))", r"\1麼", converted)
        converted = re.sub(r"那麼妹(?!妹)", "那么妹", converted)
        if self.convert_quotes:
            converted = normalize_quotes(converted)
        return converted

    def _apply_replacements(self, text: str) -> str:
        for source, target in self._replacements:
            text = text.replace(source, target)
        return text

    @staticmethod
    def _new_opencc():
        if OpenCC is None:
            raise RuntimeError("無法載入 opencc-python-reimplemented") from OPENCC_IMPORT_ERROR
        return OpenCC("s2tw")


def output_path_with_suffix(path: Path) -> Path:
    return path.with_name(f"{path.stem}{OUTPUT_SUFFIX}{path.suffix}")


def convert_text(text: str | None, replacement_paths: Iterable[Path | str] | None = None, convert_quotes: bool = True) -> str | None:
    return Converter(tuple(Path(path) for path in replacement_paths or ()), convert_quotes=convert_quotes).convert(text)


def read_text_with_fallback(path: Path, encodings: Iterable[str] = DEFAULT_ENCODINGS) -> str:
    last_error: UnicodeDecodeError | None = None
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    for encoding in ("utf-8-sig", "utf-8"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
    decoded: list[tuple[int, int, str]] = []
    non_utf_encodings = [encoding for encoding in encodings if encoding not in {"utf-8-sig", "utf-8", "utf-16"}]
    for index, encoding in enumerate(non_utf_encodings):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError as exc:
            last_error = exc
            if encoding not in {"cp950", "big5"}:
                continue
            text = data.decode(encoding, errors="replace")
        decoded.append((_readability_score(text), index, text))
    if decoded:
        return max(decoded, key=lambda item: (item[0], item[1]))[2]
    if last_error:
        raise last_error
    return data.decode("utf-8")


def _readability_score(text: str) -> int:
    score = 0
    for char in text[:20000]:
        code = ord(char)
        if "\u4e00" <= char <= "\u9fff":
            score += 3
        elif char in "，。、！？；：「」『』（）《》\n\r\t ":
            score += 1
        elif "\ue000" <= char <= "\uf8ff" or "\uac00" <= char <= "\ud7af" or char == "\ufffd":
            score -= 8
    return score


def convert_file(
    input_path: Path | str,
    output_path: Path | str,
    *,
    replacement_paths: Iterable[Path | str] | None = None,
    convert_quotes: bool = True,
    overwrite: bool = False,
) -> Path:
    source = Path(input_path)
    target = output_path_with_suffix(Path(output_path))
    if target.exists() and not overwrite:
        raise FileExistsError(f"輸出檔已存在：{target}")
    converter = Converter(tuple(Path(path) for path in replacement_paths or ()), convert_quotes=convert_quotes)
    converted = converter.convert(read_text_with_fallback(source)) or ""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(converted, encoding="utf-8", newline="\n")
    return target


def convert_directory(
    input_dir: Path | str,
    output_dir: Path | str | None = None,
    *,
    replacement_paths: Iterable[Path | str] | None = None,
    convert_quotes: bool = True,
    extensions: Iterable[str] = DEFAULT_EXTENSIONS,
    in_place: bool = False,
    overwrite: bool = False,
) -> list[Path]:
    source_root = Path(input_dir)
    target_root = source_root if in_place else Path(output_dir) if output_dir else None
    if target_root is None:
        raise ValueError("非原地轉換時必須指定 output_dir")

    allowed = {ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in extensions}
    converted_paths: list[Path] = []
    excluded_root = None
    if not in_place:
        source_root_abs = source_root.resolve()
        target_root_abs = target_root.resolve()
        if target_root_abs == source_root_abs or target_root_abs.is_relative_to(source_root_abs):
            excluded_root = target_root_abs

    for source in list(source_root.rglob("*")):
        if excluded_root and source.resolve().is_relative_to(excluded_root):
            continue
        if not source.is_file() or source.suffix.lower() not in allowed:
            continue
        if source.stem.endswith(OUTPUT_SUFFIX):
            continue
        target = source if in_place else target_root / source.relative_to(source_root)
        converted_paths.append(
            convert_file(
                source,
                target,
                replacement_paths=replacement_paths,
                convert_quotes=convert_quotes,
                overwrite=overwrite or in_place,
            )
        )
    return converted_paths
