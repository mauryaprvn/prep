# LLD Best Practices

## How to Determine Entities

A noun from the problem becomes a type only when it has a job in the software. An entity is an object that the system must tell apart from others of its kind, and track while its fields change, so it has an ID: a game, an order, an elevator car. A value object has no ID. Two value objects with equal fields are the same, so make them immutable: money, a position, a date range. An attribute is a field on one owner: a name, a floor count. Its type can be a primitive or a value object, for example `Order.total` of type `Money`. The system decides the category, not the word. An address is a value in a shop, but an entity for a power company that bills each address.

Ask these questions for each noun, in order. The first yes decides.

1. Is it another name for a noun you already have? Merge it.
2. Can you calculate it from other data? Calculate it; do not store it.
3. Is it a fact that happened once and never changes? Make it an event.
4. Is it outside the process (storage, hardware, notification), or a rule with variants? Put it behind an interface.
5. Must you tell two apart when all their fields are equal? Make it an entity with an ID.
6. Is it a small value with several fields or its own rule? Make it a value object.
7. Otherwise, make it a field of its owner.

Then write one sentence of responsibility for each type, and remove each type that no requirement needs.

Example, Tic Tac Toe: `Game` is an entity. "Grid" is another name for the board. `Board` is a field of `Game`, with its own type because it checks moves. `Position` and `Mark` are value objects. `Move` is an event. The winner is calculated from the board.

## Reading UML Class Diagrams

The notes draw class diagrams in Mermaid. A box is a type. A line says how one type knows another, and the numbers on a line say how many.

### Inside a Box

| Mark | Meaning | In Go |
|---|---|---|
| `+name` | Public | An exported name. |
| `-name` | Private | An unexported name. Go has no private; unexported means visible in the package. |
| `<<interface>>` | An interface | `type Interface interface { ... }` |
| `name Type` | A field | A struct field. |
| `Method(args) Return` | A method | A method on the type. |
| `Name~T~` | A generic type, drawn as `Name<T>` | `Cache[K, V]` |

### Lines Between Boxes

| Looks like | Mermaid | Name | Reads as | In Go |
|---|---|---|---|---|
| ![Realization](assets/lld-best-practices/01-realization.svg) | `Class ..\|> Interface` | Realization | `Class` implements `Interface`. | `Class` has every method of `Interface`. |
| ![Composition](assets/lld-best-practices/02-composition.svg) | `Whole "1" *-- "*" Part` | Composition | One `Whole` contains many `Part`s. Each part belongs to one whole only and goes with it. | `parts []*Part`, written only by `Whole`. |
| ![Aggregation](assets/lld-best-practices/03-aggregation.svg) | `Container "1" o-- "*" Item` | Aggregation | One `Container` holds many `Item`s. An item can live without the container. | `items []*Item`, filled with items made elsewhere. |
| ![Association](assets/lld-best-practices/04-association.svg) | `Client "*" --> "1" Service` | Association | Each `Client` refers to one `Service`. Many clients can share the same service. | A field `svc Service`. |
| ![Dependency](assets/lld-best-practices/05-dependency.svg) | `Client ..> Helper` | Dependency | `Client` uses a `Helper` in one call and keeps no reference. | A parameter: `Do(h Helper)`. |

Multiplicity values: `"1"` is exactly one, `"0..1"` is a pointer that can be nil, and `"*"` is many, a slice or a map.

### Choosing the Line

Ask these questions in order. The first yes decides.

1. Does A implement interface B? Realization.
2. Does A use B only inside one call? Dependency.
3. Is B a part of A that belongs to one A only and goes with A? Composition.
4. Is B a part of A that can live without A? Aggregation.
5. Does A keep B in a field for another reason? Association.

> [!TIP]
> When composition or aggregation is unclear, use association. It is never wrong, and the multiplicity still shows how many.

Sources: [Mermaid class diagram syntax](https://mermaid.js.org/syntax/classDiagram.html), [Visual Paradigm: the six relationships in UML class diagrams](https://blog.visual-paradigm.com/what-are-the-six-types-of-relationships-in-uml-class-diagrams/).
