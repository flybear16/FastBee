"""A port of the parts of owasp-java-html-sanitizer 20260313.1 that compute.

`fastbee/app/common/utils/html/rich_text_sanitizer.py` is FastBee's policy over it, the twin of
the Java ``RichTextSanitizer``.  One module per Java class of ``org.owasp.html``; the method names
are kept.  The two tables that are only data, the HTML character references and the default CSS
schema, are read from ``owasp_data.json`` (``tools/gen_owasp_data.py``).

Text is handled as Java handles it: a Python string with one character per UTF-16 code unit
(``utf16()``), so that offsets, surrogates and the tables mean what they mean in Java.
``tests/test_rich_text_oracle.py`` compares the port with the jar FastBee bundles.
"""
