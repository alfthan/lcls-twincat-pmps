import io

def load(p):
    return open(p, 'rb').read().decode('utf-8')

def save(p, s):
    open(p, 'wb').write(s.encode('utf-8'))

# 1. project file: register the new sanitizer FB and its test suite
proj = 'lcls-twincat-pmps/PMPS/PMPS.plcproj'
s = load(proj)

anchor = '    <Compile Include="MajorComponents\\InterPlcComm\\Sanitization\\FB_FallibleRealFromEtherCAT.TcPOU">\r\n      <SubType>Code</SubType>\r\n    </Compile>\r\n'
addition = anchor + '    <Compile Include="MajorComponents\\InterPlcComm\\Sanitization\\FB_BeamParamsFromEtherCAT.TcPOU">\r\n      <SubType>Code</SubType>\r\n    </Compile>\r\n'
assert s.count(anchor) == 1, s.count(anchor)
s = s.replace(anchor, addition)

anchor2 = '    <Compile Include="TestComponents\\FB_ArbToSubsys_Test.TcPOU">\r\n      <SubType>Code</SubType>\r\n    </Compile>\r\n'
addition2 = anchor2 + '    <Compile Include="TestComponents\\FB_BeamParamsFromEtherCAT_Test.TcPOU">\r\n      <SubType>Code</SubType>\r\n    </Compile>\r\n'
assert s.count(anchor2) == 1
s = s.replace(anchor2, addition2)
save(proj, s)

# 2. MAIN: instantiate the new test suite so TcUnit runs it
main = 'lcls-twincat-pmps/PMPS/MAIN.TcPOU'
m = load(main)
anchor3 = '    fbArbToSubSysTest : FB_ArbToSubsys_Test;\r\n'
assert m.count(anchor3) == 1
m = m.replace(anchor3, anchor3 + '    fbBeamParamsFromEtherCATTest : FB_BeamParamsFromEtherCAT_Test;\r\n')
save(main, m)
print('project and MAIN updated')
