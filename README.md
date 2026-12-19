# DI-Y-Not-Everything

Describe a system once, from the racks to the screens, and promise what must
survive a failure. The compiler checks every promise. If one can't be kept, it
doesn't compile, and it tells you why.

**Status: an early start.** Parsing, promise checking and text wireframes work.
Most of the outputs below are still to be built.

## Try it

Needs Python 3.9 or newer. No dependencies.

```bash
python3 diy_not_everything.py examples/shop.diy
```

```
Broken promise: Checkout works when Brussels down
  OrdersDB only lives in Brussels.
  Fix: add a copy in Ghent, or drop the promise.
```

The fixed version compiles and draws a wireframe for each thing that can fail:

```bash
python3 diy_not_everything.py examples/shop-fixed.diy
```

Run the tests:

```bash
python3 -m unittest discover -s tests
```

## The language

| Statement | Meaning |
|---|---|
| `site A { rack x4 { switch x2 cisco, server x10 } }` | A site with 4 racks |
| `site B = copy of A` | Same racks and hardware as A |
| `database DB in A, B` | A copy of DB in each listed site |
| `service Pay outside` | Someone else's service |
| `service S x4 across racks { ... }` | 4 instances of your service |
| `needs X, Y` | S can't answer without these |
| `ok becomes queued when Y down` | S keeps answering without Y |
| `screen P { ... }` | `shows`, `button L calls S`, `when S queued: "text"` |
| `promise P works when any rack down` | Also `any site`, or the name of a site, database or service |

## What the checker assumes

A promise is only as good as this model, so here it is in full:

- Service instances are placed one per rack, alternating between sites, across
  **all** sites.
- A database has a replica on **every rack** of each site it lists, and any
  surviving replica can serve reads and writes. Replication lag, quorum and
  split-brain are not modelled.
- An outside service is only down when a promise names it.
- A screen works if every service its buttons call still has an instance, and
  each thing that service needs is up or covered by a `becomes ... when` rule.
- One failure at a time: one rack, one site, or one named thing.
- Networks, switches and server capacity are parsed but not checked.
- `within 60s` is parsed but **not checked**. The compiler says so.

## Roadmap

| You write | You get | State |
|---|---|---|
| `screen` | Wireframes per failure state | Text only |
| `promise` | Static check | Works, on the model above |
| `promise` | Failover tests | Not started |
| `site`, `rack` | Network diagrams, switch configs | Not started |
| `service`, `database` | Kubernetes files, architecture diagram | Not started |
| `becomes ... when` | State flow diagrams | Not started |

The goal for a first real version:

1. The example compiles to all five outputs.
2. It catches 20 planted failover mistakes, with no false alarms.
3. Every promise it accepts also holds in a simulation on one Linux VM.
4. Change one line and every output updates to match.

## License

MIT, see [LICENSE](LICENSE).
