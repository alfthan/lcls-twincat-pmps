def load(p):
    return open(p, 'rb').read().decode('utf-8')


def save(p, s):
    open(p, 'wb').write(s.encode('utf-8'))


path = 'lcls-twincat-pmps/PMPS/MajorComponents/InterPlcComm/FB_ArbiterToSubSys_IO.TcPOU'
s = load(path)

# ---------------------------------------------------------------- header comment
old = ('This FB and its subordinate communicate through the ethercat connection between the subsystem PLC and the BAP.\r\n'
       '\r\n'
       'A beam parameter set request is sent from the subsystem to this PLC, and includes a cohort number.\r\n')
new = ('This FB and its subordinate communicate through the ethercat connection between the subsystem PLC and the BAP.\r\n'
       '\r\n'
       'Neither direction is taken straight off the %I*/%Q* image: the inbound request is passed through\r\n'
       'FB_BeamParamsFromEtherCAT, which holds the last trusted frame while the far-side PLC is stopped, the\r\n'
       'PDO exchange is unhealthy, or a field is non-finite or out of range, and only a trusted frame may\r\n'
       'add or redefine this subsystem\'s assertion in the arbiter. bRequestValid reports that verdict.\r\n'
       '\r\n'
       'A beam parameter set request is sent from the subsystem to this PLC, and includes a cohort number.\r\n')
assert s.count(old) == 1
s = s.replace(old, new)

old = ('If the cohort number is incrementing out of control, it usually means the subsysetm has some preemptive\r\n'
       'request loop (two arbiters elevating to each other), or there is a RequestAdd, RequestRemove loop.\r\n'
       '\r\n'
       '*)\r\n')
new = ('If the cohort number is incrementing out of control, it usually means the subsysetm has some preemptive\r\n'
       'request loop (two arbiters elevating to each other), or there is a RequestAdd, RequestRemove loop.\r\n'
       '\r\n'
       'History:\r\n'
       '2019-12-2, A. Wallace: created.\r\n'
       '2026-12-01, PMPS maintainers: i_RequestedBP is sanitized before use instead of being converted and\r\n'
       'consumed raw (audit finding on an unsanitized bridge PDO).\r\n'
       '\r\n'
       '*)\r\n')
assert s.count(old) == 1
s = s.replace(old, new)

# ---------------------------------------------------------------- VAR_OUTPUT
old = 'VAR_OUTPUT\r\nEND_VAR\r\nVAR_IN_OUT\r\n'
new = ('VAR_OUTPUT\r\n'
       '    // this cycle\'s request frame was trusted (link healthy, far side running, fields in range)\r\n'
       '    {attribute \'pytmc\' := \'\r\n'
       '        pv: RequestedBP:Valid\r\n'
       '        io: i\r\n'
       '        field: DESC Subsystem request frame trusted this cycle.\r\n'
       '        field: ZNAM No\r\n'
       '        field: ONAM Yes\r\n'
       '    \'}\r\n'
       '    bRequestValid : BOOL;\r\n'
       'END_VAR\r\n'
       'VAR_IN_OUT\r\n')
assert s.count(old) == 1
s = s.replace(old, new)

# ---------------------------------------------------------------- VAR declarations
old = ('    RequestedBP: ST_BeamParams;\r\n'
       '\r\n')
new = ('    RequestedBP: ST_BeamParams;\r\n'
       '\r\n'
       '    // Sanitized view of i_RequestedBP, the only request payload anything below may use.\r\n'
       '    stRequestedBP : ST_BeamParams_IO;\r\n'
       '    fbRequestSanitizer : FB_BeamParamsFromEtherCAT := (sName := \'ArbiterToSubSys.RequestedBP\'); // inbound request frame sanitizer\r\n'
       '    bPdoExchangeOk : BOOL; // bridge PDO exchange healthy this cycle\r\n'
       '\r\n')
assert s.count(old) == 1
s = s.replace(old, new)

# ---------------------------------------------------------------- implementation: request path
old = ('\r\n'
       '// Incoming request from subsystem PLC\r\n'
       'RequestedBP := IO_TO_BP(i_RequestedBP);\r\n'
       '\r\n'
       '// Update Arbiter with our request\r\n'
       'rtToggle(CLK:= i_RequestedBP.xValid); // If interface resumes, reset/catch up\r\n'
       '// xValid will go false if the PLC program on the other side is stopped. Ironically the ethercat interface continues happily.\r\n'
       '// If subsystem cohort has incremented, update beam parameter request with our arbiter\r\n'
       'IF rtToggle.Q THEN\r\n'
       '    nActiveCohort := 0;\r\n'
       'END_IF\r\n'
       '\r\n'
       'IF i_RequestedBP.nCohortInt > nRequestedCohort OR rtToggle.Q THEN\r\n'
       '    Arbiter.RemoveRequest(RequestingSystemID);\r\n'
       '    Arbiter.AddRequest(RequestingSystemID, RequestedBP,sName);\r\n'
       '    nRequestedCohort := i_RequestedBP.nCohortInt;\r\n'
       'END_IF\r\n')
new = ('\r\n'
       '// Both diagnostics read 0 for a fully valid PDO exchange; anything else means the frame may not\r\n'
       '// be what the subsystem sent.\r\n'
       'bPdoExchangeOk := NOT i_WcState AND NOT i_TxPDOState;\r\n'
       '\r\n'
       '// Incoming request from subsystem PLC. The raw %I* image is never consumed directly: the\r\n'
       '// sanitizer holds the last trusted frame while the far-side PLC is stopped (xValid goes false\r\n'
       '// when its program stops, while the ethercat interface continues happily), while the PDO\r\n'
       '// exchange is unhealthy, or while a field is non-finite or out of range, and reports the\r\n'
       '// verdict as bRequestValid. A stale, frozen or corrupt frame therefore cannot reach the\r\n'
       '// arbiter as a live beam-parameter request.\r\n'
       'fbRequestSanitizer(\r\n'
       '    i_stRaw := i_RequestedBP,\r\n'
       '    i_bLinkOk := bPdoExchangeOk\r\n'
       ');\r\n'
       'stRequestedBP := fbRequestSanitizer.stBP;\r\n'
       'bRequestValid := fbRequestSanitizer.bValid;\r\n'
       '\r\n'
       '// Trusted request, as handed to the arbiter and published for diagnostics\r\n'
       'RequestedBP := IO_TO_BP(stRequestedBP);\r\n'
       '\r\n'
       '// Update Arbiter with our request\r\n'
       'rtToggle(CLK := bRequestValid); // If interface resumes, reset/catch up\r\n'
       '// If subsystem cohort has incremented, update beam parameter request with our arbiter\r\n'
       'IF rtToggle.Q THEN\r\n'
       '    nActiveCohort := 0;\r\n'
       'END_IF\r\n'
       '\r\n'
       '// Only a trusted frame may add or redefine this subsystem\'s assertion in the arbiter.\r\n'
       'IF bRequestValid AND (stRequestedBP.nCohortInt > nRequestedCohort OR rtToggle.Q) THEN\r\n'
       '    Arbiter.RemoveRequest(RequestingSystemID);\r\n'
       '    Arbiter.AddRequest(RequestingSystemID, RequestedBP, sName);\r\n'
       '    nRequestedCohort := stRequestedBP.nCohortInt;\r\n'
       'END_IF\r\n')
assert s.count(old) == 1
s = s.replace(old, new)

# ---------------------------------------------------------------- implementation: outbound heartbeat comment
old = 'o_CurrentBP.xValid := TRUE; // This is set and held true here every cycle to prove the PLC on this side is still running\r\n'
new = ('// o_CurrentBP.xValid is this side\'s own heartbeat and is deliberately unconditional: holding it\r\n'
       '// TRUE every cycle is what tells the subsystem on the other side of the bridge that the arbiter\r\n'
       '// PLC program is still running. It is not derived from any inbound value.\r\n'
       'o_CurrentBP.xValid := TRUE;\r\n')
assert s.count(old) == 1
s = s.replace(old, new)

# ---------------------------------------------------------------- implementation: fast fault uses the same verdict
old = ('// Both of these values should be 0 for a fully valid exchange\r\n'
       'ffPMPSIO_Disconnect.i_xOK := NOT i_WcState AND NOT i_TxPDOState;\r\n')
new = 'ffPMPSIO_Disconnect.i_xOK := bPdoExchangeOk;\r\n'
assert s.count(old) == 1
s = s.replace(old, new)

save(path, s)
print('FB_ArbiterToSubSys_IO updated')
