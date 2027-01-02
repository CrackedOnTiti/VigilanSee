# Notice

`vsdem` is a research prototype written for this experiment. No file was copied from another
project. Some of its format rules follow two public parsers closely, both under the MIT license:

- dotabuff/manta (Go), Copyright (c) 2016 Elo Entertainment LLC, MIT license:
  the field path operations and their Huffman codes (`src/entities.rs`, `apply_op`, `HUFFMAN`).
- LaihoE/demoparser 0.42.2 (Rust), MIT license (its LICENSE file leaves the copyright holder as
  the template's "[year] [fullname]"): which decoder each send-table field type gets, the
  quantized float set-up, the player row rule (`src/entities.rs`, `FieldDef::decoder`,
  `QFloat::new`, `track_player`).

The MIT license is compatible with this repository's AGPL-3.0 (LICENSE.md). It asks that its notice be kept with copies or substantial portions of the
software. If code from this prototype moves into the product, keep this file with it and add
the two license texts:

```
Permission is hereby granted, free of charge, to any person obtaining a copy of this software
and associated documentation files (the "Software"), to deal in the Software without
restriction, including without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the
Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING
BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

The message and field numbers come from Valve's public protobuf definitions as tracked by
SteamDatabase/GameTracking-CS2.
