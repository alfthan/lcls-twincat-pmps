# PMPS fast fault overrides

How to arm, extend, query and release the override of a single PMPS fast fault from EPICS,
what the values mean and in which units, and what the PLC does with them.

This is the operator/integrator contract for the `Ovrd` sub-structure that
`FB_HardwareFFOutput` publishes for every registered fast fault. It describes the code as it
is in this revision; the two files that define the behaviour are

- `lcls-twincat-pmps/PMPS/DUTs/InternalDUT/ST_FFOverride.TcDUT` — the PV contract (pragmas,
  types, units) and the field documentation.
- `lcls-twincat-pmps/PMPS/MajorComponents/FastFaults/FB_HardwareFFOutput.TcPOU`, method
  `EvaluateOverrides` — the logic that stamps, clamps and runs the override, and
  `ExecuteLogging` — the diagnostics.

## 1. What an override is, and what it is not

A fast fault keeps beam off while it is faulted. An **override** ("veto" in older text) makes
*that one fault* stop counting against the beam for a bounded time. The fault itself stays
faulted, is still logged, and is still visible in `...:BeamPermitted` / `...:OK`; the FFO simply
permits the beam again until the override expires or is released.

From `FB_HardwareFFOutput.IdxCheckIn`:

```iecst
BeamPermitted := stFF.bsFF.Q1 OR stFF.Ovrd.Active OR (i_xVeto AND stFF.Info.Vetoable);
```

An override therefore

- masks the fault's contribution to `q_xFastFaultOut` only while `Ovrd.Active` is `TRUE`;
- is **per fault** — it never affects any other fast fault on the same FFO;
- is **time-bounded** — it ends by itself at `Expiration`, or earlier on `Deactivate`;
- **does not** clear the fault, reset the RS latch, or repair the condition;
- **does not** mask `RegistrationFailure` (`xFastFaultRegFail` still holds beam off);
- **does not** touch the FFO-wide veto (`EnableVeto`, `i_xVeto`) or the fault's `Vetoable` flag —
  those are separate terms in the same permit;
- is **not** an MPS/EPS/PMPS interlock bypass: those live outside this block and are unaffected.

To get beam back for real, the fault condition must be gone and the fault reset
(`...:Reset`, or `i_xAutoReset` for non-latching faults, plus `ClearFault` on the FFO).

## 2. Where the override PVs are

`FB_HardwareFFOutput` owns `astFF : ARRAY[1..PMPS_PARAM.MAX_FAST_FAULTS] OF ST_FF` (50 slots by
default), published with `pv: FF`. Each `ST_FF` publishes `Info : ST_FFInfo` and
`Ovrd : ST_FFOverride`. A fault's override PVs therefore sit under that fault's slot:

```
<FFO instance path>:FF:<slot>:Ovrd:<member>
```

`<slot>` is the `RegistrationIdx` of the `FB_FastFault` that registered there, and pytmc
generates the slot segment from the `astFF` array (the record names the IOC actually serves are
in the project's generated `.db`). To find the slot of the fault you care about, read its
identifying readbacks in the same slot:

| Member | Meaning |
| --- | --- |
| `Info:Path` | Full PLC path of the `FB_FastFault` instance |
| `Info:DevName` | Device name the fault was declared with |
| `Info:Desc` | Free-text description of the fault |
| `Info:InUse` | `TRUE` once a `FB_FastFault` registered in this slot |

**Only registered slots are evaluated.** `EvaluateOverrides` skips every slot with
`Info.InUse = FALSE`, so writing override PVs of an empty slot does nothing at all.

## 3. The PV table

Directions are the `pytmc` pragma directions of `ST_FFOverride`: `o` is written by EPICS (a
command to the PLC), `i` is written by the PLC (a readback).

| Member | Direction | Type | Unit | Contract |
| --- | --- | --- | --- | --- |
| `Ovrd:Duration` | EPICS writes | `DINT` | seconds (by convention) | Requested length for the operator UI. **Never read by the PLC** — writing it alone starts nothing. `Expiration` is what decides the length. |
| `Ovrd:Expiration` | EPICS writes | `DINT` | UTC UNIX **seconds** since 1970-01-01Z | When the override should end. Must be strictly in the future when `Activate` is pulsed. Clamped by the PLC to `StartDT + MaxTime`. |
| `Ovrd:StartDT` | EPICS writes | `DINT` | UTC UNIX **seconds** since 1970-01-01Z | Stamped by the PLC on activation. A value written from EPICS is overwritten by the next activation — read it, do not set it. |
| `Ovrd:Activate` | EPICS writes | `BOOL` | — | Momentary pushbutton: one scan `TRUE` arms (or re-arms) the override. The PLC clears it in the same cycle. |
| `Ovrd:Deactivate` | EPICS writes | `BOOL` | — | Momentary pushbutton: one scan `TRUE` ends the running override immediately. The PLC clears it in the same cycle. Wins over `Activate` in the same scan. |
| `Ovrd:ElapsedTime` | PLC writes | `DINT` | **milliseconds** | Time served since the last `Activate` pulse (`TIME_TO_UDINT(Timer.ET)`). Only meaningful while `Active` is `TRUE`. |
| `Ovrd:RemainingTime` | PLC writes | `DINT` | **milliseconds** | `Timer.PT - ElapsedTime`, floored at 0. Only meaningful while `Active` is `TRUE`. |
| `Ovrd:Active` | PLC writes | `BOOL` | — | `TRUE` while the override runs and this fault permits the beam. **The authority for "is an override in place"**. |

Common mistake: the two readback timers are **milliseconds**, the two epoch stamps are
**seconds**. A `RemainingTime` of `600000` is ten minutes; an `Expiration` of `600000` is
1970-01-07.

## 4. Arming an override

1. Read the fault's `Info:DevName` / `Info:Path` to confirm the slot (and `Info:InUse` is `TRUE`).
2. Write `Ovrd:Expiration` = **UTC UNIX seconds**, in the future — `now + length`.
3. Pulse `Ovrd:Activate` `TRUE` for one scan.
4. Confirm: `Ovrd:Active` = `TRUE`, `Ovrd:StartDT` = the timestamp the PLC stamped,
   `Ovrd:RemainingTime` counting down in ms. The log records "Override activated".

What the PLC does on that scan (`EvaluateOverrides`):

```iecst
FF.Ovrd.StartDT := TO_DINT(TO_DT(SystemTime_TO_DT(fbTime_to_UTC.out)));   // now, UTC, seconds
IF (FF.Ovrd.StartDT < FF.Ovrd.Expiration) THEN
    FF.Ovrd.Expiration := LIMIT(0, FF.Ovrd.Expiration, FF.Ovrd.StartDT + MaxTime);
    FF.Ovrd.Timer.PT := TO_DT(FF.Ovrd.Expiration) - SystemTime_TO_DT(fbTime_to_UTC.out);
END_IF
```

- `StartDT` is **overwritten** with the PLC's current UTC time, so any value written from EPICS
  is irrelevant (it is only published as an epoch-typed field for the UI).
- The requested end is clamped to `[0, now + MaxTime]`, i.e. at most about 49.7 days
  (section 6).
- The pulse timer is loaded with `Expiration - now`, so the override ends at the *absolute*
  time you asked for regardless of when in the scan it was armed.
- The shortest usable override is one second: the check requires `StartDT < Expiration` and both
  are whole seconds.

Because the clock is converted from the PLC's local time to UTC before comparing, the value you
write must be a genuine absolute epoch. Epoch seconds are timezone-free, so the trap is
*computing* them from a local wall-clock string without a timezone (a naive
`datetime.timestamp()` in Python applies the host's zone; `calendar.timegm` /
`datetime.now(timezone.utc).timestamp()` do not). The unit test derives the same quantity from
`FILETIME` as `(FILETIME / 10000000) - 11644473600`.

Example (Linux shell, `caput` from EPICS base):

```bash
PREFIX=...; FFO=...; SLOT=07          # <FFO>:FF:<SLOT>:Ovrd:* are this fault's override PVs

# 30 minutes from now, as UTC epoch seconds
caput "$PREFIX:$FFO:FF:$SLOT:Ovrd:Expiration" "$(date -u -d '+30 min' +%s)"
caput "$PREFIX:$FFO:FF:$SLOT:Ovrd:Activate" 1

caget "$PREFIX:$FFO:FF:$SLOT:Ovrd:Active" \
      "$PREFIX:$FFO:FF:$SLOT:Ovrd:StartDT" \
      "$PREFIX:$FFO:FF:$SLOT:Ovrd:RemainingTime"
```

## 5. Extending, shortening and releasing

| Goal | Do this | Effect |
| --- | --- | --- |
| **Extend** | Write a later `Expiration`, then pulse `Activate` again | `StartDT` re-stamped to now, `PT` reloaded to the new `Expiration - now`, timer restarted. `ElapsedTime` restarts at 0 — it counts since the last arm, not since the fault appeared. |
| **Shorten** | Write an earlier (still future) `Expiration`, pulse `Activate` | Same path; the timer is reloaded and the override ends at the new `Expiration`. |
| **Release now** | Pulse `Deactivate` | `Timer.PT := T#0s`, the pulse timer resets, `Active` drops in that scan, "Override released" is logged, `RemainingTime` reads 0. |

Notes:

- `Deactivate` and `Activate` in the same scan: `Deactivate` wins (`IF Deactivate … ELSIF Activate`).
- Both pushbuttons are **cleared by the PLC every scan it evaluates the fault**. They are
  momentary: a request that is not re-pulsed is not remembered, and a client that keeps the field
  `TRUE` is driving a level, not a pushbutton — leave them `FALSE` between operations.
- Releasing an override does not reset a fault that is still present: with the override gone the
  fault holds beam off again until it is cleared.

## 6. Limits, and why they exist

| Limit | Value | Why |
| --- | --- | --- |
| Longest override (`MaxTime`) | 4 294 080 s ≈ 49.7 days | `Timer.PT` is a `TIME`: 32-bit unsigned **milliseconds**, 4 294 967 295 ms max. `Expiration` is clamped to `StartDT + MaxTime` so the result cannot overflow. |
| Shortest override | 1 s | `StartDT` and `Expiration` are whole seconds and must satisfy `StartDT < Expiration`. |
| Epoch field range | 1970-01-01 … 2038-01-19 | `Expiration` / `StartDT` are signed `DINT` epoch **seconds**. |
| Readback range | 0 … 2 147 483 647 ms ≈ 24.8 days | `ElapsedTime` / `RemainingTime` are signed `DINT` **milliseconds**. A request longer than ~24.8 days cannot be represented: `RemainingTime` reads 0 for the whole override and `ElapsedTime` runs out of range, so for multi-week overrides watch `Active` and `Expiration` instead. |
| Persistence | none | `Ovrd` is not retained: a PLC restart or download clears every override. Re-arm after a download. |

## 7. Readbacks, and how to read them

- `Active` is the state: `TRUE` means this fault is currently masked. `FALSE` means it is not,
  whatever the other three fields hold.
- `RemainingTime` and `ElapsedTime` are a live countdown **only while `Active` is `TRUE`**.
  Outside an override they are whatever the pulse timer left behind rather than a countdown
  (after a `Deactivate` both read 0), so do not read them as "is an override still on".
- `StartDT` tells you when the current override was last armed — compare it with `Expiration` to
  see the length that is actually running, which may be shorter than requested after clamping.

## 8. Logging and diagnostics

`FB_HardwareFFOutput.ExecuteLogging` turns the override state changes into `FB_LogMessage`
events (TwinCAT event logger, subsystem `MPS`), with a JSON payload carrying `pmps_typecode`,
`pmps_path` (PLC path of the `FB_FastFault`) and `pmps_device_name`:

| `pmps_typecode` | Message | Severity | Raised when |
| --- | --- | --- | --- |
| 2 | `Override activated` | Warning | Rising edge of `Ovrd.Active` |
| 3 | `Override released` | Warning | Falling edge of `Ovrd.Active` — from expiry **or** from `Deactivate`; the log does not distinguish them |

Related codes from the same block: 1 `Fault, beam off` (Critical), 4 registration failure,
5 registration failure cleared, 8 `Fault cleared` (Info), 10 `FFO is alive` (Info, once a day
plus once at start-up).

Two consequences worth knowing:

- **A rejected activation is silent.** If `Expiration` is not in the future the `IF` is skipped:
  no log, no error, and the timer keeps whatever `PT` it already held (zero on a fresh
  controller, the previous override's length on a fault that already ran an override). A pulse
  in that state can therefore do nothing, or start an override of the *previous* length.
- **A lost time source is not alarmed.** `EvaluateOverrides` computes `q_xValidSyncTime`
  (`fbTime.bValid AND NOT fbGetTimeZone.bError`) but that output is not published to EPICS in
  this revision. If the controller's clock is wrong, `Expiration - now` is wrong: a clock behind
  real time stretches the request to the 49.7-day clamp, a clock ahead of it makes the check fail
  (silent rejection).

## 9. Traps

| Symptom | Cause | What to do |
| --- | --- | --- |
| `Active` stays `FALSE`, nothing logged | `Expiration` not strictly in the future (equal/past), or a clock ahead of real time, or the slot is not registered (`Info:InUse` `FALSE`) | Write `now + length` in UTC seconds, confirm `Info:InUse`, check the controller clock |
| Override runs far longer than requested | `Expiration` clamped to 49.7 days because the PLC clock was behind | Fix time sync, `Deactivate`, re-arm |
| Override ends at the wrong wall-clock time | `Expiration` written in local time, or in ms instead of s | Use absolute UTC epoch **seconds** |
| `RemainingTime` reads 0 for a running override | request longer than ~24.8 days (`DINT` ms readback limit) | Use `Active` / `Expiration` for multi-week overrides |
| Override re-arms by itself | a client holding `Activate` `TRUE` instead of pulsing it | Pulse the bit, then leave it `FALSE` |
| `Active` is `TRUE` but the beam is still off | another fault on the same FFO is faulted, `RegistrationFailure` is set, or the FFO has no valid reset (`OK` false) | Look at the other slots / `FaultHWO` / `OK` |
| `Duration` written, nothing happened | the PLC never reads `Duration` | Write `Expiration` and pulse `Activate` |

## 10. How this is verified

`PMPS/TestComponents/FB_FastFault_Test.TcPOU`, method `FFOvrdAndNextFault`, exercises the whole
path on a real `FB_HardwareFFOutput`: it converts the local system time to a UTC epoch stamp 5 s
ahead, writes `Expiration`, pulses `Activate`, asserts that the FFO permits the beam while the
override is active even though the fast fault is faulted, and asserts that the beam goes off
again once the override expires. It does not cover the `Deactivate` path, a rejected
`Expiration`, or the readback units — those are documented here from the source instead.

## 11. Related sources

- `PMPS/DUTs/InternalDUT/ST_FFOverride.TcDUT` — PV pragmas, types, member documentation.
- `PMPS/DUTs/InternalDUT/ST_FF.TcDUT`, `ST_FFInfo.TcDUT` — fault slot, `Info`/`Ovrd` layout.
- `PMPS/MajorComponents/FastFaults/FB_HardwareFFOutput.TcPOU` — `EvaluateOverrides`,
  `IdxCheckIn`, `EvaluateOutput`, `ExecuteLogging`.
- `PMPS/MajorComponents/FastFaults/FB_FastFault.TcPOU` — registers the fault and passes `i_xOK`.
- `PMPS/GVLs/PMPS_PARAM.TcGVL` — `MAX_FAST_FAULTS` (number of override slots per FFO).
