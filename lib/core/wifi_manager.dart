import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';

/// One visible Wi-Fi network from a scan.
@immutable
class WifiNetwork {
  const WifiNetwork({
    required this.ssid,
    required this.signal,
    required this.security,
    required this.inUse,
    required this.saved,
  });

  final String ssid;

  /// 0-100 as reported by NetworkManager.
  final int signal;
  final String security;
  final bool inUse;
  final bool saved;

  bool get secured => security.trim().isNotEmpty && security.trim() != '--';

  /// 0..3, for a phone-style bar icon.
  int get bars => signal >= 70
      ? 3
      : signal >= 45
      ? 2
      : signal >= 20
      ? 1
      : 0;
}

@immutable
class WifiStatus {
  const WifiStatus({
    this.supported = false,
    this.radioOn = false,
    this.connecting = false,
    this.ssid = '',
    this.signal = 0,
    this.ipAddress = '',
  });

  /// False on machines without NetworkManager (desktop dev, Android).
  final bool supported;
  final bool radioOn;
  final bool connecting;
  final String ssid;
  final int signal;
  final String ipAddress;

  bool get connected => ssid.isNotEmpty;
}

enum WifiError { none, wrongPassword, notFound, notAuthorized, timeout, failed }

@immutable
class WifiResult {
  const WifiResult(this.error, [this.detail = '']);
  final WifiError error;
  final String detail;
  bool get ok => error == WifiError.none;
}

/// Phone-style Wi-Fi control on top of NetworkManager's `nmcli`.
///
/// The kiosk user needs polkit permission for NetworkManager; the package
/// installs /etc/polkit-1/rules.d/50-beenut-networkmanager.rules for that.
class WifiManager extends ChangeNotifier {
  WifiManager._();

  static final WifiManager instance = WifiManager._();

  static const _nmcli = 'nmcli';

  WifiStatus _status = const WifiStatus();
  List<WifiNetwork> _networks = const [];
  bool _scanning = false;
  Timer? _poll;
  int _listeners = 0;
  bool? _available;

  WifiStatus get status => _status;
  List<WifiNetwork> get networks => _networks;
  bool get scanning => _scanning;

  /// Start periodic status refresh while at least one widget is watching.
  void watch() {
    _listeners++;
    if (_listeners == 1) {
      unawaited(refreshStatus());
      _poll = Timer.periodic(const Duration(seconds: 10), (_) {
        if (!_status.connecting) unawaited(refreshStatus());
      });
    }
  }

  void unwatch() {
    _listeners = (_listeners - 1).clamp(0, 1 << 30);
    if (_listeners == 0) {
      _poll?.cancel();
      _poll = null;
    }
  }

  Future<bool> _isAvailable() async {
    if (_available != null) return _available!;
    if (!Platform.isLinux) return _available = false;
    try {
      final r = await Process.run(_nmcli, const ['--version']);
      _available = r.exitCode == 0;
    } on ProcessException {
      _available = false;
    }
    return _available!;
  }

  Future<ProcessResult?> _run(
    List<String> args, {
    Duration timeout = const Duration(seconds: 8),
  }) async {
    try {
      return await Process.run(_nmcli, args).timeout(timeout);
    } on TimeoutException {
      return null;
    } on ProcessException {
      return null;
    }
  }

  Future<void> refreshStatus() async {
    if (!await _isAvailable()) {
      _set(const WifiStatus());
      return;
    }
    final radio = await _run(const ['-t', '-f', 'WIFI', 'radio']);
    final radioOn = (radio?.stdout as String? ?? '').trim() == 'enabled';
    var ssid = '';
    var signal = 0;
    var ip = '';
    var connecting = false;
    final devices = await _run(const [
      '-t',
      '-f',
      'DEVICE,TYPE,STATE,CONNECTION',
      'device',
    ]);
    String? wifiDevice;
    for (final line in _lines(devices)) {
      final f = splitTerse(line);
      if (f.length < 4 || f[1] != 'wifi') continue;
      wifiDevice = f[0];
      final state = f[2];
      if (state == 'connected') ssid = f[3];
      if (state.startsWith('connecting')) connecting = true;
      break;
    }
    if (ssid.isNotEmpty) {
      final list = await _run(const [
        '-t',
        '-f',
        'IN-USE,SIGNAL',
        'device',
        'wifi',
        'list',
        '--rescan',
        'no',
      ]);
      for (final line in _lines(list)) {
        final f = splitTerse(line);
        if (f.length >= 2 && f[0] == '*') signal = int.tryParse(f[1]) ?? 0;
      }
      if (wifiDevice != null) {
        final show = await _run([
          '-t',
          '-f',
          'IP4.ADDRESS',
          'device',
          'show',
          wifiDevice,
        ]);
        for (final line in _lines(show)) {
          final value = line.contains(':') ? line.split(':').last : line;
          if (value.isNotEmpty) {
            ip = value.split('/').first;
            break;
          }
        }
      }
    }
    _set(
      WifiStatus(
        supported: true,
        radioOn: radioOn,
        connecting: connecting,
        ssid: ssid,
        signal: signal,
        ipAddress: ip,
      ),
    );
  }

  Future<Set<String>> _savedSsids() async {
    final r = await _run(const ['-t', '-f', 'NAME,TYPE', 'connection', 'show']);
    return {
      for (final line in _lines(r))
        if (splitTerse(line) case [final name, '802-11-wireless', ...]) name,
    };
  }

  Future<void> scan() async {
    if (!await _isAvailable() || _scanning) return;
    _scanning = true;
    notifyListeners();
    try {
      final saved = await _savedSsids();
      final r = await _run(const [
        '-t',
        '-f',
        'IN-USE,SSID,SIGNAL,SECURITY',
        'device',
        'wifi',
        'list',
        '--rescan',
        'yes',
      ], timeout: const Duration(seconds: 20));
      _networks = parseWifiList(r?.stdout as String? ?? '', saved);
    } finally {
      _scanning = false;
      notifyListeners();
    }
  }

  Future<WifiResult> setRadio(bool on) async {
    final r = await _run(['radio', 'wifi', on ? 'on' : 'off']);
    await refreshStatus();
    if (on) unawaited(Future.delayed(const Duration(seconds: 2), scan));
    return _result(r);
  }

  /// Connect to [ssid]. Pass [password] for a new secured network; leave it
  /// null to reuse a saved profile.
  Future<WifiResult> connect(String ssid, {String? password}) async {
    if (!await _isAvailable()) return const WifiResult(WifiError.failed);
    final savedBefore = (await _savedSsids()).contains(ssid);
    _set(_copyStatus(connecting: true));
    ProcessResult? r;
    if (savedBefore && password == null) {
      r = await _run([
        '--wait',
        '30',
        'connection',
        'up',
        'id',
        ssid,
      ], timeout: const Duration(seconds: 35));
    } else {
      if (savedBefore) {
        // A new password replaces the stale profile.
        await _run(['connection', 'delete', 'id', ssid]);
      }
      r = await _run([
        '--wait',
        '30',
        'device',
        'wifi',
        'connect',
        ssid,
        if (password != null && password.isNotEmpty) ...['password', password],
      ], timeout: const Duration(seconds: 35));
    }
    final result = _result(r);
    if (!result.ok && !savedBefore) {
      // Don't leave a broken profile behind after a wrong password.
      await _run(['connection', 'delete', 'id', ssid]);
    }
    _set(_copyStatus(connecting: false));
    await refreshStatus();
    unawaited(scan());
    return result;
  }

  Future<WifiResult> forget(String ssid) async {
    final r = await _run(['connection', 'delete', 'id', ssid]);
    await refreshStatus();
    unawaited(scan());
    return _result(r);
  }

  WifiResult _result(ProcessResult? r) {
    if (r == null) return const WifiResult(WifiError.timeout);
    if (r.exitCode == 0) return const WifiResult(WifiError.none);
    return WifiResult(
      classifyError('${r.stderr}\n${r.stdout}'),
      '${r.stderr}'.trim(),
    );
  }

  WifiStatus _copyStatus({required bool connecting}) => WifiStatus(
    supported: _status.supported,
    radioOn: _status.radioOn,
    connecting: connecting,
    ssid: connecting ? '' : _status.ssid,
    signal: _status.signal,
    ipAddress: _status.ipAddress,
  );

  void _set(WifiStatus status) {
    _status = status;
    notifyListeners();
  }

  static Iterable<String> _lines(ProcessResult? r) =>
      (r?.stdout as String? ?? '')
          .split('\n')
          .map((l) => l.trimRight())
          .where((l) => l.isNotEmpty);

  /// Split one line of `nmcli -t` output. Colons inside values are escaped
  /// as `\:` and backslashes as `\\`.
  @visibleForTesting
  static List<String> splitTerse(String line) {
    final fields = <String>[];
    final current = StringBuffer();
    for (var i = 0; i < line.length; i++) {
      final c = line[i];
      if (c == '\\' && i + 1 < line.length) {
        current.write(line[++i]);
      } else if (c == ':') {
        fields.add(current.toString());
        current.clear();
      } else {
        current.write(c);
      }
    }
    fields.add(current.toString());
    return fields;
  }

  /// One entry per SSID (strongest access point), connected first, then by
  /// signal. Hidden networks (empty SSID) are skipped.
  @visibleForTesting
  static List<WifiNetwork> parseWifiList(String output, Set<String> saved) {
    final best = <String, WifiNetwork>{};
    for (final line in output.split('\n')) {
      final f = splitTerse(line.trimRight());
      if (f.length < 4) continue;
      final ssid = f[1];
      if (ssid.isEmpty) continue;
      final network = WifiNetwork(
        ssid: ssid,
        signal: int.tryParse(f[2]) ?? 0,
        security: f[3],
        inUse: f[0] == '*',
        saved: saved.contains(ssid),
      );
      final old = best[ssid];
      if (old == null ||
          network.inUse ||
          (!old.inUse && network.signal > old.signal)) {
        best[ssid] = network;
      }
    }
    final list = best.values.toList()
      ..sort((a, b) {
        if (a.inUse != b.inUse) return a.inUse ? -1 : 1;
        return b.signal.compareTo(a.signal);
      });
    return list;
  }

  @visibleForTesting
  static WifiError classifyError(String text) {
    final t = text.toLowerCase();
    if (t.contains('secrets were required') ||
        t.contains('802-1x') ||
        t.contains('invalid passphrase') ||
        t.contains('password') ||
        t.contains('psk')) {
      return WifiError.wrongPassword;
    }
    if (t.contains('no network with ssid') || t.contains('not found')) {
      return WifiError.notFound;
    }
    if (t.contains('not authorized') || t.contains('insufficient privileges')) {
      return WifiError.notAuthorized;
    }
    if (t.contains('timeout') || t.contains('timed out')) {
      return WifiError.timeout;
    }
    return WifiError.failed;
  }
}
