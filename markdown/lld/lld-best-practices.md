# LLD Best Practices

## How to Determine Entities

A noun from the problem becomes a type only when it has a job in the software. An entity is an object that the system must tell apart from others of its kind, and track while its fields change, so it has an ID: a game, an order, an elevator car. A value object has no ID. Two value objects with equal fields are the same, so make them immutable: money, a position, a date range. An attribute is a field on one owner: a name, a floor count. Its type can be a primitive or a value object, for example `Order.total` of type `Money`. The system decides the category, not the word. An address is a value in a shop, but an entity for a power company that bills each address.

Ask these questions for each noun, in order. The first yes decides. A row says what the noun becomes in the code, not what the real-world thing is.

1. Is it a variant of another type, such as a group of a chat? Attribute: a kind field on that type, `Chat.kind`. Add a subtype only when the variant has its own behaviour.
2. Can you calculate it from other data? Derived: calculate it; do not store it. A calculated value with its own type, such as the tick `Status`, stays derived.
3. Is it outside the process (storage, clock, hardware, notification), or a rule with variants? Interface, also when the code holds it as a func field.
4. Is it a fact that happened once and never changes? Event. You can say it in the past tense with a time: "Alice sent X at 9:05". A quote, an offer or a command did not happen. An error is a value, and a method is never an event.
5. Is its job to implement one of your interfaces? Implementation: a strategy such as `LRU`, an adapter such as `MemoryStore`, or a fake. A type with a job of its own that also implements an interface, such as an elevator `Car`, goes on to the next questions.
6. Does it get its own named type with no ID? Value object, immutable: `Seq`, `Money`, `Level`.
7. Must you tell two apart when all their fields are equal, or does the design keep one stateful component of it? Entity: `Chat`, `Ride`, `Server`.
8. Otherwise, make it a field of its owner with a built-in type: a time, a flag, a name. Attribute.

Nouns come from two places: the problem statement, and the requirements and clarifying answers. "A playlist edit must not change the playback" adds a copy of the tracks that no sentence of the problem names. Sort both kinds with the same questions.

Name each type with the noun of the problem: `Chat` for "chat". Use another name only when the noun is ambiguous or names a state, such as "online" → `Hub`. Then use one name for each type everywhere: the problem statement, the noun table, the code and the class diagram. When the problem says "grid" and the code says `Board`, map "grid" to `Board` once in the noun list, and use `Board` after that. Keep the original prompt unchanged. A reader must never map one name to another after that list.

Then write one sentence of responsibility for each type. For each type, ask what fails if you remove it. If nothing fails at this scope, make it a field. The eight questions give a default. When the scope changes the answer, say so: an immutable record can have an identity, and a derived value can be cached.

Example, Tic Tac Toe: `Game` is an entity. `Board` is a field of `Game`, with its own type because it checks moves. `Position` and `Mark` are value objects. `Move` is an event. The winner is calculated from the board.

Users: a user has an account, a name and a profile photo, and these change. If the design owned that state, `User` would be an entity. Most LLD problems leave accounts and profiles to an account service, so the design only needs to tell users apart. "User" then becomes the value object `UserID`, and each piece of user state goes to the type that owns it:

| User state | Where it lives |
|---|---|
| Account, name, photo | The account service, out of scope |
| State that differs per group, chat or booking | The per-context type, such as `Member` or `Attendee` |
| State that follows devices or sessions, such as online | The type that holds the connections or sessions |
| One value per user that the design writes | The type that writes it, keyed by `UserID` |

Make `User` an entity when the scope includes state that changes for the whole user, such as the profile, preferences, a plan or a block list.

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
