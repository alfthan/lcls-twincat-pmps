import uuid

decl = '''(* Sanitizes the ST_BeamParams_IO image exchanged over the PMPS_PRE arbiter bridge.

   The bridge image is linked straight to a %I*/%Q* terminal variable, so its contents are only
   ever as good as the far-side PLC program and the link underneath it: a stopped peer leaves its
   last frame sitting in the image with xValid FALSE, a working-counter or TxPDO error delivers a
   frame that may not be what was sent, and a REAL field can arrive as NaN/Inf or outside the span
   the DUT documents. None of that is safe to consume as a live beam-parameter set, so this FB is
   the only gate between the image and the logic on this side of the bridge.

   A frame is trusted only when the caller reports the PDO exchange healthy, the far side reports
   xValid (it drops when the peer's program stops - the ethercat interface carries on happily), and
   every numeric field is finite and inside its documented span. While a frame is not trusted the
   last trusted frame is held unchanged, so downstream logic keeps working from the last value the
   far side actually meant, and bValid reports the verdict for the caller to gate on. Sustained
   rejection raises bError and is logged once, with a matching log on recovery.

   The FB holds no hardware links and writes nothing back to the image: the caller keeps owning its
   outgoing xValid/xValidToggle heartbeat. Use it on both sides of the bridge.

   Usage (arbiter PLC, one instance per subsystem):
     fbSanitizer(i_stRaw := i_stRequestedBP, i_bLinkOk := bPdoExchangeOk);
     IF fbSanitizer.bValid THEN
         ... consume fbSanitizer.stBP ...
     END_IF

   History:
   2026-12-01, PMPS maintainers: created so the arbiter bridge PDOs are no longer consumed raw
   (audit finding on FB_ArbiterToSubSys_IO.i_RequestedBP). *)
FUNCTION_BLOCK FB_BeamParamsFromEtherCAT
VAR_INPUT
    i_stRaw : ST_BeamParams_IO; // raw PDO image, consumed nowhere else
    i_bLinkOk : BOOL; // PDO exchange healthy (no working-counter or TxPDO-state error), from the caller's diagnostics
    tInvalidTimeout : TIME := T#5S; // how long frames may keep failing every check before bError is raised
    sName : STRING := 'BeamParams'; // instance name, used in log messages
END_VAR
VAR_OUTPUT
    stBP : ST_BeamParams_IO; // last trusted frame; held unchanged while the raw frame is not trusted
    bValid : BOOL; // TRUE: stBP is this cycle's frame. FALSE: stBP is the held last trusted frame
    bInputInvalid : BOOL; // this cycle's raw frame was rejected (peer stopped, link bad, non-finite or out-of-range field)
    bError : BOOL; // raised while frames have been failing every check for longer than tInvalidTimeout
END_VAR
VAR
    stLastTrusted : ST_BeamParams_IO; // most recent frame that passed every check
    tonInvalid : TON; // measures how long frames have been rejected
    rtError : R_TRIG; // reports the transition into bError once
    ftError : F_TRIG; // reports the return to trusted frames once
    fbLog : FB_LogMessage := (
        eSevr := TcEventSeverity.Error,
        eSubsystem := E_Subsystem.MPS
    );
END_VAR
'''

impl = '''
bInputInvalid := NOT (i_bLinkOk AND i_stRaw.xValid AND M_FieldsOk());

tonInvalid(IN := bInputInvalid, PT := tInvalidTimeout);
bError := tonInvalid.Q;

// Only a frame that passes every check replaces what is held; anything else is served from the
// last trusted frame, which is the last value the far side actually meant.
IF NOT bInputInvalid THEN
    stLastTrusted := i_stRaw;
END_IF

stBP := stLastTrusted;
bValid := NOT bInputInvalid;

rtError(CLK := bError);
IF rtError.Q THEN
    fbLog(sMsg := CONCAT(sName, ': beam parameter frames rejected for longer than timeout, holding last trusted frame'));
END_IF

ftError(CLK := bError);
IF ftError.Q THEN
    fbLog(sMsg := CONCAT(sName, ': beam parameter frames trusted again'), eSevr := TcEventSeverity.Info);
END_IF
'''

method_decl = '''(* TRUE when every numeric field of the current raw frame is finite and inside the span its DUT
   documents. Booleans, veto bits, bit masks and the cohort counter carry no span of their own; they
   are covered by the frame-level xValid and link checks in the body of the FB. *)
METHOD M_FieldsOk : BOOL
VAR
    nIdx : UINT; // slot index over the attenuator and aperture arrays
END_VAR
VAR CONSTANT
    cMinTransmission : REAL := 0.0; // fully attenuated
    cMaxTransmission : REAL := 1.0; // full transmission
    cMinAperture : REAL := 0.0; // a closed slit; a negative gap is not physical
END_VAR
'''

method_impl = '''
M_FieldsOk := FALSE;

// Pre-optic attenuation: finite and inside its documented 0..1 span.
IF NOT IsFinite(x := F_REAL(in := i_stRaw.nTran)) THEN
    RETURN;
END_IF
IF (i_stRaw.nTran < cMinTransmission) OR (i_stRaw.nTran > cMaxTransmission) THEN
    RETURN;
END_IF

// Photon energy carried with the set: must at least be usable in a comparison.
IF NOT IsFinite(x := F_REAL(in := i_stRaw.neV)) THEN
    RETURN;
END_IF

// Per-attenuator transmission.
FOR nIdx := 1 TO PMPS_GVL.AUX_ATTENUATORS DO
    IF NOT IsFinite(x := F_REAL(in := i_stRaw.astAttenuators[nIdx].nTran)) THEN
        RETURN;
    END_IF
    IF (i_stRaw.astAttenuators[nIdx].nTran < cMinTransmission) OR (i_stRaw.astAttenuators[nIdx].nTran > cMaxTransmission) THEN
        RETURN;
    END_IF
END_FOR

// Aperture gaps.
FOR nIdx := 1 TO PMPS_GVL.MAX_APERTURES DO
    IF NOT IsFinite(x := F_REAL(in := i_stRaw.astApertures[nIdx].Width)) THEN
        RETURN;
    END_IF
    IF NOT IsFinite(x := F_REAL(in := i_stRaw.astApertures[nIdx].Height)) THEN
        RETURN;
    END_IF
    IF (i_stRaw.astApertures[nIdx].Width < cMinAperture) OR (i_stRaw.astApertures[nIdx].Height < cMinAperture) THEN
        RETURN;
    END_IF
END_FOR

M_FieldsOk := TRUE;
'''


def guid():
    return "{" + str(uuid.uuid4()) + "}"


xml = '<?xml version="1.0" encoding="utf-8"?>\n' \
      '<TcPlcObject Version="1.1.0.1">\n' \
      '  <POU Name="FB_BeamParamsFromEtherCAT" Id="' + guid() + '" SpecialFunc="None">\n' \
      '    <Declaration><![CDATA[' + decl + ']]></Declaration>\n' \
      '    <Implementation>\n' \
      '      <ST><![CDATA[' + impl + ']]></ST>\n' \
      '    </Implementation>\n' \
      '    <Method Name="M_FieldsOk" Id="' + guid() + '">\n' \
      '      <Declaration><![CDATA[' + method_decl + ']]></Declaration>\n' \
      '      <Implementation>\n' \
      '        <ST><![CDATA[' + method_impl + ']]></ST>\n' \
      '      </Implementation>\n' \
      '    </Method>\n' \
      '  </POU>\n' \
      '</TcPlcObject>\n'

path = 'lcls-twincat-pmps/PMPS/MajorComponents/InterPlcComm/Sanitization/FB_BeamParamsFromEtherCAT.TcPOU'
data = b'\xef\xbb\xbf' + xml.replace('\n', '\r\n').encode('utf-8')
open(path, 'wb').write(data)
print("written", len(data))
