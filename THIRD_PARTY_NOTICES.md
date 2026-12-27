# Third-party notices

Film Library's own code is released under the [MIT License](LICENSE). The following third-party work is
reused, bundled or accessed. Each stays under its own terms.

## Included in the source code

**Catppuccin Macchiato** colour palette (<https://github.com/catppuccin/catppuccin>), MIT License,
Copyright (c) 2021 Catppuccin.

> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
> associated documentation files (the "Software"), to deal in the Software without restriction, including
> without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the
> following conditions: The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY
> KIND.

## Bundled in the standalone executables only

The source code needs only the Python standard library. The executables built with PyInstaller also contain:

| Component | License |
|---|---|
| CPython and its standard library | [PSF License](https://docs.python.org/3/license.html), which also lists the licenses of the libraries shipped with Python (OpenSSL, zlib, and others) |
| Tcl/Tk | [Tcl/Tk license](https://www.tcl-lang.org/software/tcltk/license.html) (BSD style) |
| PyInstaller bootloader | [GPL 2.0 or later with an exception](https://pyinstaller.org/en/stable/license.html) that allows distributing the built program under any license |

## Required at run time, not distributed

**FFmpeg** (`ffprobe`), installed by the user: <https://ffmpeg.org/legal.html>.

## Data downloaded by the user

No data is distributed with this project. What the application downloads keeps its own terms, which the MIT
License of the code does not change:

- **IMDb non-commercial datasets**: for personal and non-commercial use only
  (<https://developer.imdb.com/non-commercial-datasets/>). Information courtesy of IMDb
  (<https://www.imdb.com>). Used with permission.
- **Wikipedia** TV movie lists: text available under
  [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Credit Wikipedia if you share the lists.
- **Wikidata** production companies: [CC0](https://creativecommons.org/publicdomain/zero/1.0/).

The Hallmark and Studio TF1 America websites are only asked whether a page exists, following their
`robots.txt`. All product and company names belong to their owners; this project is not affiliated with or
endorsed by any of them.
