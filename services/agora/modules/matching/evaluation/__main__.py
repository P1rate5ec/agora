"""CLI: `python -m agora.modules.matching.evaluation {evaluate,build-dataset,synthetic} --help`."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .dataset import load_dataset, save_dataset
from .synthetic import build_synthetic

DEFAULT_OUT = Path("matching-eval-out")


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _systems(names: list[str], model: str):
    from agora.core.config import get_settings
    from agora.core.embeddings import HashingEmbedder

    from .evaluate import System

    s = get_settings()
    out = []
    for n in names:
        if n in ("random", "random-same-field"):
            out.append(System(n, "baseline", model="-"))
        elif n == "hashing":
            out.append(System(n, "production", HashingEmbedder(s.embedding_dim), "hashing-stand-in", s.embedding_dim))
        elif n == "model":
            name = model or s.embedding_model
            if not name:
                out.append(System(n, "production", model="-", unavailable="no model: set AGORA_EMBEDDING_MODEL or "
                                                                           "--model"))
                continue
            try:
                import fastembed  # noqa: F401
            except ImportError:
                out.append(System(n, "production", model=name, dim=s.embedding_dim,
                                  unavailable='fastembed is not installed (pip install ".[embeddings]")'))
                continue
            from agora.core.embeddings_local import FastEmbedEmbedder

            emb = FastEmbedEmbedder(name, s.embedding_dim, cache_dir=s.embedding_cache_dir or None)
            out.append(System(n, "production", emb, name, s.embedding_dim))
        else:
            raise SystemExit(f"unknown system {n!r} (random, random-same-field, hashing, model)")
    return out


def cmd_evaluate(a: argparse.Namespace) -> int:
    from agora.main import load_modules

    from .evaluate import evaluate
    from .report import render_markdown, write_json

    load_modules()  # import every module's tables and handlers, as the app does
    ds = build_synthetic(seed=a.seed) if a.synthetic else load_dataset(a.dataset)
    cutoff = a.cutoff or ds.meta.get("cutoff_hint")
    if not cutoff:
        raise SystemExit("--cutoff is required for this dataset")
    result = evaluate(ds, _systems(a.systems.split(","), a.model), cutoff=int(cutoff), horizon=a.horizon,
                      max_team=a.max_team, min_pre_works=a.min_pre_works, reps=a.bootstrap, seed=a.seed,
                      max_queries=a.max_queries, prior_check=not a.no_prior_check, log=_log)
    out = Path(a.out)
    write_json(result, out / "result.json")
    md = render_markdown(result)
    (out / "report.md").write_text(md, encoding="utf-8")
    print(md)
    _log(f"wrote {out / 'result.json'} and {out / 'report.md'}")
    return 0


def cmd_build(a: argparse.Namespace) -> int:
    from .openalex import (
        DEFAULT_HOME,
        PoliteCachingTransport,
        SliceClient,
        build_openalex_dataset,
        contact_settings,
    )

    mailto, key = contact_settings()
    mailto = a.mailto or mailto
    if not mailto:
        _log("warning: no contact address (pass --mailto); OpenAlex asks API users for one")
    if not key:
        _log("note: no OpenAlex API key in settings; using the anonymous rate limits")
    y0, y1 = (int(x) for x in a.years.split("-"))
    transport = PoliteCachingTransport(a.cache_dir or DEFAULT_HOME / "http", min_interval=a.min_interval,
                                       mailto=mailto, api_key=key, offline=a.offline)
    client = SliceClient(transport=transport, timeout=30.0)
    ds = build_openalex_dataset(client, [t.strip() for t in a.terms.split(",") if t.strip()], (y0, y1),
                                n_authors=a.authors, topic_ids=[t for t in a.topic_ids.split(",") if t] or None,
                                topics_per_term=a.topics_per_term, seed_pages=a.seed_pages, horizon=a.horizon,
                                log=_log)
    out = Path(a.out) if a.out else DEFAULT_HOME / "datasets" / f"openalex-{y0}-{y1}-{len(ds.authors)}.json"
    save_dataset(ds, out)
    _log(f"requests sent: {transport.sent}, cache hits: {transport.cache_hits}; wrote {out}")
    return 0


def cmd_synthetic(a: argparse.Namespace) -> int:
    save_dataset(build_synthetic(seed=a.seed), a.out)
    _log(f"wrote {a.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m agora.modules.matching.evaluation",
                                description="Held-out co-author evaluation of Agora matching")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("evaluate", help="score production matching and baselines")
    src = e.add_mutually_exclusive_group(required=True)
    src.add_argument("--dataset", help="dataset JSON (from build-dataset)")
    src.add_argument("--synthetic", action="store_true", help="built-in synthetic fixture (harness check only)")
    e.add_argument("--systems", default="random,random-same-field,hashing,model")
    e.add_argument("--model", default="", help="fastembed model name (default: AGORA_EMBEDDING_MODEL)")
    e.add_argument("--cutoff", type=int, default=None, help="first held-out publication year")
    e.add_argument("--horizon", type=int, default=2)
    e.add_argument("--max-team", type=int, default=25)
    e.add_argument("--min-pre-works", type=int, default=2)
    e.add_argument("--bootstrap", type=int, default=1000)
    e.add_argument("--seed", type=int, default=7)
    e.add_argument("--max-queries", type=int, default=None)
    e.add_argument("--no-prior-check", action="store_true")
    e.add_argument("--out", default=str(DEFAULT_OUT))
    e.set_defaults(func=cmd_evaluate)
    b = sub.add_parser("build-dataset", help="pull a dense OpenAlex slice (network; cached on disk)")
    b.add_argument("--terms", default="bioinformatics,computational biology")
    b.add_argument("--topic-ids", default="", help="OpenAlex topic ids (T...), comma separated; overrides --terms")
    b.add_argument("--topics-per-term", type=int, default=3)
    b.add_argument("--years", default="2016-2023", help="seed slice years; the cut-off hint is the last horizon")
    b.add_argument("--horizon", type=int, default=2)
    b.add_argument("--authors", type=int, default=300)
    b.add_argument("--seed-pages", type=int, default=10, help="pages of 200 slice works used to pick authors")
    b.add_argument("--mailto", default="")
    b.add_argument("--min-interval", type=float, default=0.2)
    b.add_argument("--cache-dir", default="")
    b.add_argument("--offline", action="store_true", help="answer only from the cache")
    b.add_argument("--out", default="")
    b.set_defaults(func=cmd_build)
    s = sub.add_parser("synthetic", help="write the synthetic fixture to a file")
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--out", required=True)
    s.set_defaults(func=cmd_synthetic)
    a = p.parse_args(argv)
    return int(a.func(a))


if __name__ == "__main__":
    raise SystemExit(main())
