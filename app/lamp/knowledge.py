"""Company / shop / household knowledge: the .md files in app/content/knowledge, searched with BM25."""
import collections, math, pathlib, re

DIR = pathlib.Path(__file__).resolve().parents[1] / "content/knowledge"


def tokens(s):
    return re.findall(r"[^\W_]+", s.lower())


class Knowledge:
    def __init__(self):
        self.load()

    def load(self):
        self.chunks = []
        for f in sorted(DIR.glob("*.md")):
            for block in re.split(r"\n(?=## )", f.read_text()):
                if block.strip():
                    self.chunks.append((f.stem, block.strip()))
        self.tf = [collections.Counter(tokens(c)) for _, c in self.chunks]
        self.df = collections.Counter(w for t in self.tf for w in t)
        self.avg = sum(sum(t.values()) for t in self.tf) / max(1, len(self.tf))

    def search(self, query, books=None, k=3):
        n, scored = len(self.chunks), []
        for i, t in enumerate(self.tf):
            if books and self.chunks[i][0] not in books:
                continue
            size, s = sum(t.values()), 0.0
            for w in set(tokens(query)):
                if t[w]:
                    idf = math.log(1 + (n - self.df[w] + .5) / (self.df[w] + .5))
                    s += idf * t[w] * 2.2 / (t[w] + 1.2 * (.25 + .75 * size / self.avg))
            scored.append((s, i))
        scored.sort(reverse=True)
        best = [self.chunks[i] for s, i in scored[:k] if s > 0]
        # a question in another language shares no words with English notes: hand over the whole small book instead
        if not best and books:
            best = [c for c in self.chunks if c[0] in books][:8]
        return best
