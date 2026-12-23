# Video roles for CPU accesses

`darc_cyty.display.accesses(address, ram, colour, read)` accepts a vector of
bus addresses and boolean masks selecting physical RAM and colour RAM.
The caller supplies `read(device, offset)`, returning bytes immediately
before each access. The device is `vic` or `cia2` for a scalar register
offset and `ram` for a vector of sprite pointer addresses. Values may be
scalars when they are constant across the batch.

The result maps each matching role to a boolean mask in input order.
An address may have multiple simultaneous roles. Matrix text, bitmap
colours, character sets, bitmaps, sprite pointers and sprite data follow
the selected VIC bank and registers. RAM behind character ROM is excluded.
Colour RAM requires the caller’s explicit physical mapping.

These roles describe selected storage. Pixel visibility and latched fetches
require independent raster evidence. The same selection rules apply to
`display.snapshot(memory, state)` and the observed extents in `typed.rows`.
