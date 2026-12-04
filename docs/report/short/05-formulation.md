# 5. Mathematical Formulation

*Owner: Muhammad Fasih Ud Din (scorer, hash chain); Muhammad Hamza Farooq (MCP features, schema drift).*

## 5.1 Features and profile

**MCP calls.** Categorical: `argument_shape` (keys and value types), `value_class` (each string argument as `private_ip`, `public_ip`, `domain`, `path` or `other`), `outcome`. Numeric: `result_size` in bytes.

**Skill runs.** Categorical: `binaries` (programs run), `write_targets` (folders written), `destinations` (each connection attempt as `class:port`). Numeric: `processes`, `binaries_n`, `writes_n`, `destinations_n`. Duration is left out, because it depends on machine load.

The profile of an artefact *a* (one tool or one skill) is its window *W*: the last *w* = 100 observations of *a* that raised no alert. No judgement is made while |*W*| < *m* = 30 (the warm-up).

## 5.2 Scores

**Never-seen rule (categorical).** With *U*_*f* the union of the values of feature *f* over *W* and *C* = 10 000 the score cap:

```text
(5.1)   s_f(o) = C   if o[f] holds a value not in U_f,   else 0
```

**Upward z-score (numeric).** With *n* values in *W*, *S* = Σ *x*ᵢ and *Q* = Σ *x*ᵢ², for a new value *x*:

```text
(5.2)   above  = n·x − S
(5.3)   spread = max( n·Q − S²,  n²,  ⌊S² / 100⌋ )
(5.4)   s_f(x) = 0                                     if above ≤ 0
        s_f(x) = min( C, ⌊ √⌊ above² · 10⁶ / spread ⌋ ⌋ )  otherwise
```

Since z = (x − μ)/σ = (n·x − S)/√(n·Q − S²), the score is 1000·z, computed with integers only, so it is identical on every machine and can be stored in a hash-chained record. The two extra terms of *spread* keep σ at least max(1, μ/10), so a perfectly regular history does not turn one extra process into an infinite z. Only upward moves are scored.

## 5.3 Alert

```text
(5.5)   composite(o) = max over f of s_f(o)
(5.6)   D(o)         = { f : s_f(o) ≥ 4000 }          (z ≥ 4)
(5.7)   alert(o)     = ( |W| ≥ m )  and  ( D(o) is not empty )
```

The alert names the top three features of *D*. An observation that raised an alert never joins *W*, so a repeated attack alerts every time; the cost is that an honest change in behaviour keeps alerting until it is re-baselined (FYP II).

## 5.4 Hash chain

Record *i* stores

```text
(5.8)   h_i = SHA256( canon[ "cim-record/2", h_(i−1), artefact_id, artefact_type,
                             artefact_name, artefact_origin, kind, ts, payload ] )
```

with *h*₀ = 64 zeros and canon the canonical JSON encoding. `cim verify-chain` recomputes every *h*ᵢ in order and requires ids 1, 2, 3 … with no gap. Editing, re-dating, moving or deleting a past record changes every later hash. Deleting the newest records or rebuilding the whole chain still gives a valid chain, which only the tip hash and the record count kept off the host catch (`--expect-tip`, `--min-count`).
