# Brand

## Fonts

From Google Fonts:

- **Headings and body**: Instrument Sans
- **Accent (a tagline or a quote)**: Instrument Serif
- **Identifiers, tool calls, code and diffs**: JetBrains Mono

Amounts, times and counts are in Instrument Sans with tabular figures, so they line up in a column.

A page's title is 28px, a section's 18px, text 15px and small text 13px. Instrument Serif is only in the logo and the Copilot's greeting.

## Colors

- **Primary**: Sea Green `#06D6A0`, Midnight text
- **Secondary**: Marigold `#FFC145`, Midnight text
- **Tertiary**: Coral `#F78C6B`, Midnight text
- **Information**: Cerulean `#118AB2`, for shapes and not behind text
- **Highlight or alert**: Raspberry `#EF476F`, for shapes and not behind text
- **An action that can't be undone**: Dark Raspberry `#C4204A`, white text
- **Ink on light backgrounds**: Midnight `#073B4C`
- **Ink on dark backgrounds**: Sea Mist `#CDD8DB`

Use Sea Green, Marigold and Coral when three things sit side by side, such as a claim's states or chart series. Add Cerulean fourth and Raspberry fifth.

### Color with a meaning

| Color | Means | Light: text on tint | Dark: text on tint |
|---|---|---|---|
| Blue | The agent is working | `#0B5C78` on `#DCEFF6` | `#8AD4EC` on `#0F4459` |
| Amber | A person is needed | `#7A4B00` on `#FFF1D1` | `#FFD685` on `#473A1C` |
| Green | Approved, paid, kept | `#05664D` on `#DCF7EF` | `#5EE8C2` on `#0F4540` |
| Red | Declined, failed, refused, rolled back | `#A31236` on `#FDE4EA` | `#FFA3B7` on `#4D2233` |
| Grey | Waiting, stopped, finished | `#4A6B77` on `#E9EFF1` | `#B4C7CD` on `#1B414D` |

- A status is a dot and a word. Only a decision or a verdict gets a tinted tag.
- A view has at most one Sea Green button. Other buttons are outlined or plain. The Copilot and a dialog are views of their own.
- Text is at 4.5:1 or more on its background.

## Icons

From Lucide, and only where an icon helps someone recognize or scan. `sparkles` is only ever the Copilot and `bot` only the claim agent. A button with only an icon has a tooltip and a name for screen readers.

## Surfaces

- **Light mode**: page background `#F0F4F5`, white panels and cards
- **Dark mode**: page background `#061F29`, panels and cards `#0C2F3B`

Panels are rounded, with a thin outline on all four sides: `#D5E0E3` in light mode and `#1D4654` in dark. Sea Green and Marigold are too bright for small text, so darken them for headings and body text on light backgrounds and lighten them on dark ones.

## Avoid

- Borders on one edge of a panel, and thin lines across the top of the page
- Heavy use of gradient fills

## Motion

Only where work happens, such as a pulsing dot, and never when the computer asks for reduced motion.

A button that waits for the backend shows a spinner in its icon's place and says what is happening, such as "Signing off". A page that loads shows a skeleton: gray blocks in the shape of what is coming.

## Tone

Plain business English in US spelling. Short labels, no jargon and no exclamation marks. Money is in US dollars, such as $1,250.00, and dates are written as Jul 20, 2026.
