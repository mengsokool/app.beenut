import 'package:beenut/core/wifi_manager.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('splitTerse', () {
    test('splits on colons and unescapes', () {
      expect(WifiManager.splitTerse(r'*:STC_IOT:76:WPA2'), [
        '*',
        'STC_IOT',
        '76',
        'WPA2',
      ]);
      expect(WifiManager.splitTerse(r' :Cafe\:Free:40:'), [
        ' ',
        'Cafe:Free',
        '40',
        '',
      ]);
      expect(WifiManager.splitTerse(r'a\\b:c'), [r'a\b', 'c']);
    });
  });

  group('parseWifiList', () {
    const output =
        '*:STC_IOT:76:WPA2\n'
        ' :Shop 5G:40:WPA1 WPA2\n'
        ' :Shop 5G:81:WPA1 WPA2\n'
        ' ::55:WPA2\n'
        ' :Guest:30:\n'
        ' :Cafe\\:Free:12:--\n';

    test('dedupes by SSID, keeps connected first then strongest', () {
      final list = WifiManager.parseWifiList(output, {'Shop 5G'});
      expect(list.map((n) => n.ssid), [
        'STC_IOT',
        'Shop 5G',
        'Guest',
        'Cafe:Free',
      ]);
      expect(list.first.inUse, isTrue);
      expect(list[1].signal, 81);
      expect(list[1].saved, isTrue);
      expect(list[1].secured, isTrue);
      expect(list[2].secured, isFalse);
      expect(list[3].secured, isFalse);
    });

    test('signal bars', () {
      final list = WifiManager.parseWifiList(output, const {});
      expect(list.map((n) => n.bars), [3, 3, 1, 0]);
    });
  });

  test('classifyError', () {
    expect(
      WifiManager.classifyError(
        'Error: Connection activation failed: Secrets were required, but not provided.',
      ),
      WifiError.wrongPassword,
    );
    expect(
      WifiManager.classifyError('Error: No network with SSID \'X\' found.'),
      WifiError.notFound,
    );
    expect(
      WifiManager.classifyError('Error: Not authorized to control networking.'),
      WifiError.notAuthorized,
    );
    expect(
      WifiManager.classifyError('Error: Timeout expired (30 seconds)'),
      WifiError.timeout,
    );
    expect(WifiManager.classifyError('boom'), WifiError.failed);
  });
}
