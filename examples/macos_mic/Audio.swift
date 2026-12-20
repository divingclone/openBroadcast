import CoreAudio
import Foundation

let systemID = AudioObjectID(kAudioObjectSystemObject)
func address(_ key: UInt32) -> AudioObjectPropertyAddress {
  AudioObjectPropertyAddress(mSelector: key, mScope: kAudioObjectPropertyScopeGlobal, mElement: 0)
}
func ids(_ obj: UInt32, _ key: UInt32) -> [UInt32] {
  var a = address(key)
  var n: UInt32 = 0
  guard AudioObjectGetPropertyDataSize(obj, &a, 0, nil, &n) == 0, n > 0 else { return [] }
  var result = [UInt32](repeating: 0, count: Int(n) / 4)
  guard AudioObjectGetPropertyData(obj, &a, 0, nil, &n, &result) == 0 else { return [] }
  return result
}
func name(_ obj: UInt32, _ key: UInt32 = kAudioObjectPropertyName) -> String {
  var a = address(key)
  var n = UInt32(MemoryLayout<CFString>.size)
  var value: Unmanaged<CFString>?
  guard AudioObjectGetPropertyData(obj, &a, 0, nil, &n, &value) == 0, let v = value else {
    return ""
  }
  return v.takeRetainedValue() as String
}
func setValue(_ obj: UInt32, _ key: UInt32, _ value: UInt32) -> OSStatus {
  var a = address(key)
  var x = value
  return AudioObjectSetPropertyData(obj, &a, 0, nil, 4, &x)
}
func fail(_ msg: String) -> Never {
  FileHandle.standardError.write(Data((msg + "\n").utf8))
  exit(1)
}

func waitFor(_ check: () -> Bool) {
  for _ in 0..<60 {
    if check() { return }
    Thread.sleep(forTimeInterval: 0.05)
  }
  fail("Device change timed out")
}

let input = kAudioHardwarePropertyDefaultInputDevice
let target = "BlackHole 2ch"
func current() -> UInt32 { ids(systemID, input).first ?? 0 }
func devices() -> [UInt32] { ids(systemID, kAudioHardwarePropertyDevices) }
func uid(_ id: UInt32) -> String { name(id, kAudioDevicePropertyDeviceUID) }

let args = CommandLine.arguments
guard args.count >= 2 else { fail("Expected command") }
switch args[1] {
case "show", "hide":
  let show = args[1] == "show"
  guard
    let box = ids(systemID, kAudioHardwarePropertyBoxList).first(where: {
      name($0, kAudioBoxPropertyBoxUID) == "BlackHole2ch_UID"
    })
  else { fail("Missing BlackHole 2ch box") }
  if !show {
    for selector in [
      input, kAudioHardwarePropertyDefaultOutputDevice,
      kAudioHardwarePropertyDefaultSystemOutputDevice,
    ] {
      if let id = ids(systemID, selector).first, name(id) == target {
        fail("BlackHole is still a default device")
      }
    }
  }
  guard setValue(box, kAudioBoxPropertyAcquired, show ? 1 : 0) == 0 else {
    fail("Cannot switch BlackHole")
  }
  waitFor { devices().contains { name($0) == target } == show }
case "save":
  let value = uid(current())
  guard !value.isEmpty, name(current()) != target else {
    fail("Select a physical default microphone first")
  }
  print(value)
case "restore", "select":
  let restore = args[1] == "restore"
  if restore && name(current()) != target { exit(0) }
  guard args.count == 3 else { fail("Expected input UID") }
  if !restore && uid(current()) != args[2] { fail("Default input changed during startup") }
  let matching = devices().filter { restore ? uid($0) == args[2] : name($0) == target }
  guard matching.count == 1, setValue(systemID, input, matching[0]) == 0 else {
    fail("Cannot switch input")
  }
  waitFor { current() == matching[0] }
default: fail("Unknown command")
}
