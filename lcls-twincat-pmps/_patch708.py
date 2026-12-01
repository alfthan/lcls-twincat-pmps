"""Task 708 / audit finding #1382: validate pointers and indices in FB_LinearDeviceStateTable.

Applies exact-match replacements to the TcPOU (XML) file while preserving CRLF line endings.
Every replacement must match exactly once, otherwise the script aborts without writing.
"""
import sys

ROOT = 'lcls-twincat-pmps/PMPS/MajorComponents/'


def patch(rel_path, pairs):
    path = ROOT + rel_path
    with open(path, 'rb') as fp:
        raw = fp.read()
    has_bom = raw.startswith(b'\xef\xbb\xbf')
    text = raw.decode('utf-8-sig')
    if '\r\n' not in text:
        sys.exit('no CRLF in %s' % rel_path)
    text = text.replace('\r\n', '\n')
    for old, new in pairs:
        count = text.count(old)
        if count != 1:
            sys.exit('%s: expected 1 match, got %d for: %r' % (rel_path, count, old[:90]))
        text = text.replace(old, new)
    out = text.replace('\n', '\r\n').encode('utf-8-sig' if has_bom else 'utf-8')
    with open(path, 'wb') as fp:
        fp.write(out)
    print('patched %s' % rel_path)


READ_CHECK = (
    "    (* The hash table returns the value pointer it holds for the entry. Validate it before dereferencing\n"
    "       it: an entry left with the 16#0000_0000 placeholder, or any other null value pointer, would\n"
    "       otherwise fault the controller. Report the failure through bOk instead. *)\n"
    "    IF pRefPtr <> 0 THEN\n"
    "        getValue := pRefPtr^;\n"
    "    ELSE\n"
    "        bOk := FALSE;\n"
    "    END_IF\n"
)

patch('FB_LinearDeviceStateTable.TcPOU', [
    # ------------------------------------------------------------------ header
    (
        "(* This function block implements simple database. Data element values are stored in the hash table.  *)\n"
        "{attribute 'no_check'}\n",
        "(* This function block implements simple database. Data element values are stored in the hash table.  *)\n"
        "\n"
        "(* Implicit checks are switched off for this block ('no_check' below), so the block validates every\n"
        "   value it receives or reads back itself:\n"
        "   - A_Add bounds-checks the dataPool index returned by A_GetIndexAtPosPtr against\n"
        "     PMPS_GVL.MAX_DEVICE_STATES and removes the 16#0000_0000 placeholder entry again when the insert\n"
        "     cannot be completed.\n"
        "   - A_GetFirst, A_GetNext, A_Lookup and A_Remove only dereference the value pointer returned by the\n"
        "     hash table when it is not null; otherwise they clear bOk so the caller sees a failed read\n"
        "     instead of an access violation.\n"
        "\n"
        "   History:\n"
        "   2026-12-01 - Scirix Agent: validate the hash-table value pointer and the dataPool index, and roll\n"
        "                back the placeholder entry when A_Add cannot complete (audit finding #1382).\n"
        " *)\n"
        "{attribute 'no_check'}\n",
    ),
    # ------------------------------------------------------------ declarations
    (
        "    pRefPtr        : POINTER TO ST_DeviceState := 0;\n"
        "    indexOfElem    : ULINT;(* Integer value (max. size: x86=>32bit, x64=>64bit)*)\n",
        "    pRefPtr        : POINTER TO ST_DeviceState := 0;(* Value pointer read back from the hash table, validated before every dereference *)\n"
        "    indexOfElem    : ULINT;(* Integer value (max. size: x86=>32bit, x64=>64bit), validated against dataPool before it is used as an index *)\n",
    ),
    # ------------------------------------------------------------------ A_Add
    (
        "(* Adds entry to the table *)\n"
        "MEMSET( ADR( getValue ), 0, SIZEOF( getValue ) );\n"
        "getPosPtr := 0;\n"
        "\n"
        "fbTable.A_Add( hTable := hTable, key := key, putValue := 16#0000_0000(* we will set this value later *), getPosPtr=>getPosPtr, bOk=>bOk );(* Add new element to the table, getPosPtr points to the new entry *)\n"
        "IF fbTable.bOk THEN(* Success *)\n"
        "    fbTable.A_GetIndexAtPosPtr( hTable := hTable, putPosPtr := getPosPtr, getValue =>indexOfElem, bOk=>bOk );(* Get array index of getPosPtr entry *)\n"
        "    IF fbTable.bOk THEN(* Success *)\n"
        "        pRefPtr     := ADR( dataPool[indexOfElem] );(* Get pointer to the data element *)\n"
        "\n"
        "        pRefPtr^ := putValue;(* copy application value *)\n"
        "\n"
        "        fbTable.A_Add( hTable := hTable, key := key, putValue := pRefPtr, bOk=>bOk );(* Assign the entry value = pointer to the data element *)\n"
        "        IF fbTable.bOk THEN(* Success *)\n"
        "            getValue := putValue;\n"
        "        END_IF\n"
        "    END_IF\n"
        "END_IF\n",
        "(* Adds entry to the table *)\n"
        "MEMSET( ADR( getValue ), 0, SIZEOF( getValue ) );\n"
        "getPosPtr := 0;\n"
        "pRefPtr := 0;\n"
        "bOk := FALSE;\n"
        "\n"
        "fbTable.A_Add( hTable := hTable, key := key, putValue := 16#0000_0000(* placeholder, we will set this value later *), getPosPtr=>getPosPtr, bOk=>bOk );(* Add new element to the table, getPosPtr points to the new entry *)\n"
        "IF fbTable.bOk THEN(* Success *)\n"
        "    fbTable.A_GetIndexAtPosPtr( hTable := hTable, putPosPtr := getPosPtr, getValue =>indexOfElem, bOk=>bOk );(* Get array index of getPosPtr entry *)\n"
        "    (* indexOfElem addresses dataPool, so an index outside the declared 0..MAX_DEVICE_STATES range would\n"
        "       give a pointer past the end of the pool and pRefPtr^ would overwrite another variable. Implicit\n"
        "       checks are switched off for this block, therefore the index is validated here. *)\n"
        "    IF fbTable.bOk AND indexOfElem <= UDINT_TO_ULINT( PMPS_GVL.MAX_DEVICE_STATES ) THEN(* Success *)\n"
        "        pRefPtr     := ADR( dataPool[indexOfElem] );(* Get pointer to the data element *)\n"
        "\n"
        "        pRefPtr^ := putValue;(* copy application value *)\n"
        "\n"
        "        fbTable.A_Add( hTable := hTable, key := key, putValue := pRefPtr, bOk=>bOk );(* Assign the entry value = pointer to the data element *)\n"
        "        IF fbTable.bOk THEN(* Success *)\n"
        "            getValue := putValue;\n"
        "        END_IF\n"
        "    ELSE\n"
        "        (* The placeholder entry is already in the table but could not be completed, so it still holds\n"
        "           the 16#0000_0000 value pointer: remove it again so that a later read cannot dereference a\n"
        "           null pointer. *)\n"
        "        fbTable.A_Remove( key := key, hTable := hTable, putPosPtr := getPosPtr, bOk=>bOk );\n"
        "        bOk := FALSE;\n"
        "    END_IF\n"
        "END_IF\n",
    ),
    # -------------------------------------------------------------- A_GetFirst
    (
        "(* Get first entry position pointer and value *)\n"
        "MEMSET( ADR( getValue ), 0, SIZEOF( getValue ) );\n"
        "getPosPtr := 0;\n"
        "\n"
        "fbTable.A_GetFirst( hTable := hTable, putPosPtr := putPosPtr, getValue=>pRefPtr, getPosPtr=>getPosPtr, bOk=>bOk );\n"
        "IF fbTable.bOk THEN\n"
        "    getValue := pRefPtr^;\n"
        "END_IF\n",
        "(* Get first entry position pointer and value *)\n"
        "MEMSET( ADR( getValue ), 0, SIZEOF( getValue ) );\n"
        "getPosPtr := 0;\n"
        "pRefPtr := 0;\n"
        "bOk := FALSE;\n"
        "\n"
        "fbTable.A_GetFirst( hTable := hTable, putPosPtr := putPosPtr, getValue=>pRefPtr, getPosPtr=>getPosPtr, bOk=>bOk );\n"
        "IF fbTable.bOk THEN\n" + READ_CHECK + "END_IF\n",
    ),
    # --------------------------------------------------------------- A_GetNext
    (
        "(* Get next entry position pointer and value *)\n"
        "MEMSET( ADR( getValue ), 0, SIZEOF( getValue ) );\n"
        "getPosPtr := 0;\n"
        "bOk := FALSE;\n"
        "\n"
        "IF putPosPtr = 0 THEN\n"
        "    RETURN;\n"
        "END_IF\n"
        "\n"
        "fbTable.A_GetNext( hTable := hTable, putPosPtr := putPosPtr, getValue=>pRefPtr, getPosPtr=>getPosPtr, bOk=>bOk );\n"
        "IF fbTable.bOk THEN\n"
        "    getValue := pRefPtr^;\n"
        "END_IF\n",
        "(* Get next entry position pointer and value *)\n"
        "MEMSET( ADR( getValue ), 0, SIZEOF( getValue ) );\n"
        "getPosPtr := 0;\n"
        "pRefPtr := 0;\n"
        "bOk := FALSE;\n"
        "\n"
        "IF putPosPtr = 0 THEN\n"
        "    RETURN;\n"
        "END_IF\n"
        "\n"
        "fbTable.A_GetNext( hTable := hTable, putPosPtr := putPosPtr, getValue=>pRefPtr, getPosPtr=>getPosPtr, bOk=>bOk );\n"
        "IF fbTable.bOk THEN\n" + READ_CHECK + "END_IF\n",
    ),
    # --------------------------------------------------------------- A_Lookup
    (
        "(* Lookup for entry by key  *)\n"
        "MEMSET( ADR( getValue ), 0, SIZEOF( getValue ) );\n"
        "getPosPtr := 0;\n"
        "\n"
        "fbTable.A_Lookup( key := key, hTable := hTable, putPosPtr := putPosPtr, getValue=>pRefPtr, getPosPtr=>getPosPtr, bOk=>bOk );\n"
        "IF fbTable.bOk THEN\n"
        "    getValue := pRefPtr^;\n"
        "END_IF\n",
        "(* Lookup for entry by key  *)\n"
        "MEMSET( ADR( getValue ), 0, SIZEOF( getValue ) );\n"
        "getPosPtr := 0;\n"
        "pRefPtr := 0;\n"
        "bOk := FALSE;\n"
        "\n"
        "fbTable.A_Lookup( key := key, hTable := hTable, putPosPtr := putPosPtr, getValue=>pRefPtr, getPosPtr=>getPosPtr, bOk=>bOk );\n"
        "IF fbTable.bOk THEN\n" + READ_CHECK + "END_IF\n",
    ),
    # --------------------------------------------------------------- A_Remove
    (
        "(* Search for entry and remove it *)\n"
        "MEMSET( ADR( getValue ), 0, SIZEOF( getValue ) );\n"
        "getPosPtr := 0;\n"
        "\n"
        "fbTable.A_Remove( key := key, hTable := hTable, putPosPtr := putPosPtr, getValue=>pRefPtr, getPosPtr=>getPosPtr, bOk=>bOk );\n"
        "IF fbTable.bOk THEN\n"
        "    getValue := pRefPtr^;\n"
        "END_IF\n",
        "(* Search for entry and remove it *)\n"
        "MEMSET( ADR( getValue ), 0, SIZEOF( getValue ) );\n"
        "getPosPtr := 0;\n"
        "pRefPtr := 0;\n"
        "bOk := FALSE;\n"
        "\n"
        "fbTable.A_Remove( key := key, hTable := hTable, putPosPtr := putPosPtr, getValue=>pRefPtr, getPosPtr=>getPosPtr, bOk=>bOk );\n"
        "IF fbTable.bOk THEN\n" + READ_CHECK + "END_IF\n",
    ),
])
