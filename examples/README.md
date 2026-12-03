# Examples

`dexpi-reference-pid.xml` is the reference P&ID published with the DEXPI 2.0.1 specification (drawing 123/A93): pumps, a tank, heat exchangers, control valves, instruments and loops. Use it to try the plugin:

```bash
schemantics init "Demo plant" --root demo-plant
schemantics import-dexpi examples/dexpi-reference-pid.xml --unit area-47 --root demo-plant
schemantics view --root demo-plant
```

Source: <https://dexpi.org/specification/2.0.1/html/appendix/reference_pid.html> (file: `_static/reference_pid.xml`). © DEXPI Initiative, provided under the [Creative Commons Attribution 4.0 International License (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/). Redistributed unchanged. It is not covered by this repository's Apache-2.0 licence.

The tests and evals use this file too, to check that an unchanged drawing exports byte for byte and that exports pass the official schema.
