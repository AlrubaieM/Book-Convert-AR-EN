# Font identity reference

The Adobe PDF Reference, version 1.6, chapter 5, page 408 defines
CIDToGIDMap as a two-byte big-endian mapping for embedded Type 2 CIDFonts,
with Identity as its default. This was checked against the primary reference:
[Adobe PDF Reference](https://opensource.adobe.com/dc-acrobat-sdk-docs/pdfstandards/pdfreference1.6.pdf).

Native subset font names must remain distinct. The supplied sample has 533
full font/GID pairs and 530 pairs after incorrectly dropping subset identities.
The three additional pairs were two spaces and a dot; six source crops and all
nine regenerated atlas sheets were inspected. No source wording changed.
