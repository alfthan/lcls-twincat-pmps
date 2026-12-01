import uuid

decl = '''{attribute 'call_after_init'}
FUNCTION_BLOCK FB_BeamParamsFromEtherCAT_Test EXTENDS TcUnit.FB_TestSuite
VAR_INPUT
END_VAR
VAR_OUTPUT
END_VAR
VAR
END_VAR
'''

impl = '''Sanitizer();'''

method_decl = '''(* Exercises the bridge PDO sanitizer: a trusted frame passes straight through, every rejection
   reason (peer stopped, link bad, non-finite field, out-of-range field) holds the last trusted
   frame instead, recovery serves live data again, and sustained rejection raises bError.

   History:
   2026-12-01, PMPS maintainers: created with FB_BeamParamsFromEtherCAT. *)
METHOD Sanitizer
VAR_INPUT
END_VAR
VAR
    stGoodFrame : ST_BeamParams_IO; // frame that passes every check
    stTestFrame : ST_BeamParams_IO; // frame under test, derived from stGoodFrame
    fNaN : REAL; // holds a NaN bit pattern for the non-finite case
    pNaN : POINTER TO DWORD; // writes the NaN bit pattern into fNaN
END_VAR
VAR_INST
    fbSanitizer : FB_BeamParamsFromEtherCAT; // default 5s timeout, never latches bError here
    fbSanitizerLatching : FB_BeamParamsFromEtherCAT := (tInvalidTimeout := T#0S); // latches at once
END_VAR
'''

method_impl = '''
// A frame the arbiter would accept: full transmission constrains nothing but is inside the span.
stGoodFrame.nTran := 0.5;
stGoodFrame.nCohortInt := 7;
stGoodFrame.astAttenuators[1].nTran := 0.75;
stGoodFrame.astApertures[1].Width := 5.0;
stGoodFrame.astApertures[1].Height := 5.0;
stGoodFrame.xValid := TRUE;

// Quiet NaN, built through a pointer so no compiler constant folding is involved.
fNaN := 1.0;
pNaN := ADR(fNaN);
pNaN^ := 16#7F_C0_00_00;

TEST('Trusted frame passes through');
fbSanitizer(i_stRaw := stGoodFrame, i_bLinkOk := TRUE);
AssertTrue(fbSanitizer.bValid, 'A frame that passes every check must be reported as live');
AssertFalse(fbSanitizer.bInputInvalid, 'A frame that passes every check must not be reported invalid');
AssertTrue(fbSanitizer.stBP.nTran = stGoodFrame.nTran, 'Trusted transmission must be forwarded unchanged');
AssertTrue(fbSanitizer.stBP.nCohortInt = stGoodFrame.nCohortInt, 'Trusted cohort must be forwarded unchanged');
TEST_FINISHED();

TEST('Peer stopped holds the last trusted frame');
stTestFrame := stGoodFrame;
stTestFrame.xValid := FALSE; // what the far side leaves behind when its program stops
stTestFrame.nTran := 0.25;
stTestFrame.nCohortInt := stGoodFrame.nCohortInt + 1;
fbSanitizer(i_stRaw := stTestFrame, i_bLinkOk := TRUE);
AssertFalse(fbSanitizer.bValid, 'A frame with xValid FALSE must not be reported as live');
AssertTrue(fbSanitizer.bInputInvalid, 'A frame with xValid FALSE must be reported invalid');
AssertTrue(fbSanitizer.stBP.nTran = stGoodFrame.nTran, 'Last trusted transmission must be held');
AssertTrue(fbSanitizer.stBP.nCohortInt = stGoodFrame.nCohortInt, 'Held frame must keep the last trusted cohort');
TEST_FINISHED();

TEST('Unhealthy link holds the last trusted frame');
stTestFrame := stGoodFrame;
stTestFrame.nTran := 0.25;
fbSanitizer(i_stRaw := stTestFrame, i_bLinkOk := FALSE);
AssertFalse(fbSanitizer.bValid, 'A frame read over an unhealthy link must not be reported as live');
AssertTrue(fbSanitizer.stBP.nTran = stGoodFrame.nTran, 'Last trusted transmission must be held');
TEST_FINISHED();

TEST('Non-finite transmission holds the last trusted frame');
stTestFrame := stGoodFrame;
stTestFrame.nTran := fNaN;
fbSanitizer(i_stRaw := stTestFrame, i_bLinkOk := TRUE);
AssertFalse(fbSanitizer.bValid, 'A NaN transmission must not be reported as live');
AssertTrue(fbSanitizer.bInputInvalid, 'A NaN transmission must be reported invalid');
AssertTrue(fbSanitizer.stBP.nTran = stGoodFrame.nTran, 'Last trusted transmission must be held');
TEST_FINISHED();

TEST('Out-of-range attenuation holds the last trusted frame');
stTestFrame := stGoodFrame;
stTestFrame.nTran := 1.5; // more than full transmission, outside the DUT span
fbSanitizer(i_stRaw := stTestFrame, i_bLinkOk := TRUE);
AssertFalse(fbSanitizer.bValid, 'An out-of-range transmission must not be reported as live');
AssertTrue(fbSanitizer.stBP.nTran = stGoodFrame.nTran, 'Last trusted transmission must be held');
TEST_FINISHED();

TEST('Out-of-range attenuator and aperture hold the last trusted frame');
stTestFrame := stGoodFrame;
stTestFrame.astAttenuators[2].nTran := -0.1; // negative transmission is not physical
fbSanitizer(i_stRaw := stTestFrame, i_bLinkOk := TRUE);
AssertFalse(fbSanitizer.bValid, 'A negative attenuator transmission must not be reported as live');
AssertTrue(fbSanitizer.stBP.astAttenuators[2].nTran = stGoodFrame.astAttenuators[2].nTran, 'Last trusted attenuator must be held');

stTestFrame := stGoodFrame;
stTestFrame.astApertures[2].Width := -1.0; // negative gap is not physical
fbSanitizer(i_stRaw := stTestFrame, i_bLinkOk := TRUE);
AssertFalse(fbSanitizer.bValid, 'A negative aperture width must not be reported as live');
AssertTrue(fbSanitizer.stBP.astApertures[2].Width = stGoodFrame.astApertures[2].Width, 'Last trusted aperture must be held');
TEST_FINISHED();

TEST('Recovery serves the live frame again');
stTestFrame := stGoodFrame;
stTestFrame.nTran := 0.125;
stTestFrame.nCohortInt := stGoodFrame.nCohortInt + 1;
fbSanitizer(i_stRaw := stTestFrame, i_bLinkOk := TRUE);
AssertTrue(fbSanitizer.bValid, 'A trusted frame after a rejection must be reported as live');
AssertTrue(fbSanitizer.stBP.nTran = 0.125, 'Live transmission must replace the held one on recovery');
AssertTrue(fbSanitizer.stBP.nCohortInt = stTestFrame.nCohortInt, 'Live cohort must replace the held one on recovery');
TEST_FINISHED();

TEST('Sustained rejection raises bError');
fbSanitizerLatching(i_stRaw := stTestFrame, i_bLinkOk := TRUE);
AssertFalse(fbSanitizerLatching.bError, 'A trusted frame must not raise bError');
stTestFrame.xValid := FALSE;
fbSanitizerLatching(i_stRaw := stTestFrame, i_bLinkOk := TRUE);
AssertTrue(fbSanitizerLatching.bError, 'Frames rejected past the timeout must raise bError');
TEST_FINISHED_NAMED('Sustained rejection raises bError');
'''


def guid():
    return "{" + str(uuid.uuid4()) + "}"


xml = '<?xml version="1.0" encoding="utf-8"?>\n' \
      '<TcPlcObject Version="1.1.0.1">\n' \
      '  <POU Name="FB_BeamParamsFromEtherCAT_Test" Id="' + guid() + '" SpecialFunc="None">\n' \
      '    <Declaration><![CDATA[' + decl + ']]></Declaration>\n' \
      '    <Implementation>\n' \
      '      <ST><![CDATA[' + impl + ']]></ST>\n' \
      '    </Implementation>\n' \
      '    <Method Name="Sanitizer" Id="' + guid() + '">\n' \
      '      <Declaration><![CDATA[' + method_decl + ']]></Declaration>\n' \
      '      <Implementation>\n' \
      '        <ST><![CDATA[' + method_impl + ']]></ST>\n' \
      '      </Implementation>\n' \
      '    </Method>\n' \
      '  </POU>\n' \
      '</TcPlcObject>\n'

path = 'lcls-twincat-pmps/PMPS/TestComponents/FB_BeamParamsFromEtherCAT_Test.TcPOU'
data = b'\xef\xbb\xbf' + xml.replace('\n', '\r\n').encode('utf-8')
open(path, 'wb').write(data)
print("written", len(data))
