# Payment State Recovery Engine — Design Direction

## Three stylistic approaches

### Theme Name: Ledger Signal
Very restrained fintech operations console with paper-like surfaces, ink typography, and amber signals for risk and recovery. It makes the decision boundary feel auditable rather than decorative.

**Probability:** 0.07

### Theme Name: Night Watch
Dark incident-response workspace with electric status traces and high-contrast event lanes. It emphasizes urgency and live operational control.

**Probability:** 0.03

### Theme Name: Civic Instrument
Light, public-infrastructure-inspired interface with generous whitespace, steel-blue structure, and red/green validation markers. It makes system behavior legible to technical and non-technical judges.

**Probability:** 0.09

## Selected approach: Ledger Signal

### Design Movement
Swiss editorial information design interpreted through a modern fintech operations console: disciplined alignment, strong typographic hierarchy, visible evidence, and minimal ornament.

### Core Principles
1. Every visual element should clarify state, provenance, or next action.
2. Evidence gets the strongest contrast; decoration stays quiet.
3. Use asymmetry and offset panels to mirror the fact that payment events arrive out of order.
4. Amber marks uncertainty and attention; green confirms deterministic safety; red is reserved for blocked or unsafe transitions.

### Color Philosophy
The base is warm ledger paper and deep ink navy to evoke an auditable record. A singular saffron amber identifies drift and recovery opportunities without turning the product into an alarm console. Muted steel and moss-green support evidence and successful repair. Color is semantic, not ornamental.

### Layout Paradigm
A persistent left rail establishes the operating context. The main canvas uses an offset two-column composition: a dense evidence lane on the left and a larger decision surface on the right. Metrics sit above the evidence as a horizontal readout, while the active payment case is pulled forward with a ruled timeline.

### Signature Elements
1. Hairline ledger rules and numbered event markers.
2. Amber “drift” flags that use a small angled notch rather than pill-heavy UI.
3. Monospaced identifiers and timestamps paired with editorial serif section titles.

### Interaction Philosophy
Interactions should feel like inspecting a record, not navigating a marketing site. Hover reveals provenance, selection highlights the exact evidence row, and destructive or consequential actions require an explicit deterministic-gate explanation.

### Animation
Use short 160–220ms transitions for selection, tab changes, and metric refreshes. Event rows enter with a subtle left-to-right reveal, staggered by 35ms. Never animate numerical values in a way that obscures the final value. Respect reduced-motion preferences.

### Typography System
Use `DM Sans` for interface text and `IBM Plex Mono` for IDs, timestamps, amounts, and machine states. Headings use DM Sans at high weight with tight tracking; labels use uppercase IBM Plex Mono at 11–12px with generous letter spacing. Avoid generic Inter styling.

### Brand Essence
A judgeable, evidence-first control surface for safely recovering revenue when payment systems disagree. **Precise, accountable, composed.**

### Brand Voice
Headlines are direct and operational. CTAs describe the safe action rather than hype it. Microcopy names the evidence and the guardrail.

Example lines: “Repair only when the ledger agrees.” and “The second attempt is blocked by design.”

### Wordmark & Logo
Use a compact geometric mark: a payment ring interrupted by a recovery arrow and closed by a check notch. Pair it with a custom-spaced uppercase wordmark in the interface, but keep the symbol independent so it works as a favicon.

### Signature Brand Color
**Saffron Signal — `#E4A11B`**, an ownable amber used only for drift, attention, and proposed recovery.

## Style Decisions

- Keep the dashboard intentionally evidence-first and avoid decorative gradients.
- Use the generated recovery mark as the primary brand symbol and the generated ledger grid as a quiet canvas texture.
- Do not use mock customer reviews, ratings, or testimonials.
