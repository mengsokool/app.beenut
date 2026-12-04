import 'package:flutter/cupertino.dart';
import 'package:flutter/material.dart';

import '../../../core/i18n.dart';
import '../../../core/wifi_manager.dart';
import '../../../core/workbench_tokens.dart';
import '../../common/virtual_keyboard.dart';

IconData wifiBarsIcon(int bars) => switch (bars) {
  3 => Icons.wifi_rounded,
  2 => Icons.wifi_2_bar_rounded,
  1 => Icons.wifi_1_bar_rounded,
  _ => Icons.wifi_1_bar_rounded,
};

String wifiErrorText(BuildContext context, WifiResult result, String ssid) {
  final key = switch (result.error) {
    WifiError.none => 'wifi_ok',
    WifiError.wrongPassword => 'wifi_err_password',
    WifiError.notFound => 'wifi_err_not_found',
    WifiError.notAuthorized => 'wifi_err_permission',
    WifiError.timeout => 'wifi_err_timeout',
    WifiError.failed => 'wifi_err_failed',
  };
  return I18n.t(context, key, args: {'ssid': ssid});
}

/// Phone-style Wi-Fi settings: on/off, current network, scan list, tap to join.
class WifiSettingsPanel extends StatefulWidget {
  const WifiSettingsPanel({super.key});

  @override
  State<WifiSettingsPanel> createState() => _WifiSettingsPanelState();
}

class _WifiSettingsPanelState extends State<WifiSettingsPanel> {
  final WifiManager _wifi = WifiManager.instance;
  String _busySsid = '';

  @override
  void initState() {
    super.initState();
    _wifi.watch();
    _wifi.scan();
  }

  @override
  void dispose() {
    _wifi.unwatch();
    super.dispose();
  }

  void _toast(String text, {bool error = false}) {
    final colors = context.workbenchColors;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          behavior: SnackBarBehavior.floating,
          margin: const EdgeInsets.all(12),
          backgroundColor: error ? colors.danger : null,
          content: Text(text),
        ),
      );
  }

  Future<void> _join(WifiNetwork network) async {
    if (_busySsid.isNotEmpty) return;
    if (network.inUse) return;
    String? password;
    if (network.secured && !network.saved) {
      password = await _askPassword(network.ssid);
      if (password == null || !mounted) return;
    }
    await _connect(network.ssid, password);
  }

  Future<void> _connect(String ssid, String? password) async {
    setState(() => _busySsid = ssid);
    final result = await _wifi.connect(ssid, password: password);
    if (!mounted) return;
    setState(() => _busySsid = '');
    _toast(wifiErrorText(context, result, ssid), error: !result.ok);
    if (result.error == WifiError.wrongPassword) {
      final retry = await _askPassword(ssid);
      if (retry != null && mounted) await _connect(ssid, retry);
    }
  }

  Future<String?> _askPassword(String ssid) async {
    String? entered;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (_) => BeenutFullscreenKeyboard(
        initialText: '',
        obscure: true,
        label: I18n.t(context, 'wifi_password_for', args: {'ssid': ssid}),
        confirmLabel: I18n.t(context, 'wifi_connect'),
        onSave: (value) => entered = value,
      ),
    );
    return entered;
  }

  Future<void> _forget(WifiNetwork network) async {
    final yes = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(I18n.t(context, 'wifi_forget')),
        content: Text(
          I18n.t(context, 'wifi_forget_confirm', args: {'ssid': network.ssid}),
        ),
        actions: [
          OutlinedButton(
            onPressed: () => Navigator.pop(context, false),
            style: OutlinedButton.styleFrom(minimumSize: const Size(112, 48)),
            child: Text(I18n.t(context, 'cancel')),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            style: FilledButton.styleFrom(minimumSize: const Size(112, 48)),
            child: Text(I18n.t(context, 'wifi_forget')),
          ),
        ],
      ),
    );
    if (yes == true) await _wifi.forget(network.ssid);
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: _wifi,
      builder: (context, _) {
        final status = _wifi.status;
        final colors = context.workbenchColors;
        if (!status.supported) {
          return Padding(
            padding: const EdgeInsets.all(16),
            child: Text(
              I18n.t(context, 'wifi_unsupported'),
              style: TextStyle(color: colors.muted),
            ),
          );
        }
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Material(
              color: colors.surface,
              child: SwitchListTile(
                key: const ValueKey('wifi-radio'),
                minTileHeight: 64,
                value: status.radioOn,
                onChanged: (on) => _wifi.setRadio(on),
                secondary: Icon(
                  status.radioOn ? Icons.wifi_rounded : Icons.wifi_off_rounded,
                ),
                title: Text(
                  I18n.t(context, 'wifi_title'),
                  style: const TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                subtitle: Text(
                  !status.radioOn
                      ? I18n.t(context, 'wifi_off')
                      : status.connecting
                      ? I18n.t(context, 'wifi_connecting')
                      : status.connected
                      ? '${I18n.t(context, 'wifi_connected')} · ${status.ssid}'
                      : I18n.t(context, 'wifi_not_connected'),
                ),
              ),
            ),
            if (status.radioOn && status.connected)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
                child: Wrap(
                  spacing: 20,
                  children: [
                    Text(
                      '${I18n.t(context, 'wifi_signal')} ${status.signal}%',
                      style: TextStyle(color: colors.muted, fontSize: 13),
                    ),
                    if (status.ipAddress.isNotEmpty)
                      Text(
                        '${I18n.t(context, 'wifi_ip')} ${status.ipAddress}',
                        style: TextStyle(color: colors.muted, fontSize: 13),
                      ),
                  ],
                ),
              ),
            if (status.radioOn) ...[
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 16, 4, 4),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        I18n.t(context, 'wifi_networks'),
                        style: TextStyle(
                          color: colors.muted,
                          fontSize: 12,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                    if (_wifi.scanning)
                      const Padding(
                        padding: EdgeInsets.all(14),
                        child: CupertinoActivityIndicator(radius: 9),
                      )
                    else
                      IconButton(
                        key: const ValueKey('wifi-rescan'),
                        tooltip: I18n.t(context, 'wifi_refresh'),
                        style: IconButton.styleFrom(
                          minimumSize: const Size.square(48),
                        ),
                        onPressed: _wifi.scan,
                        icon: const Icon(Icons.refresh_rounded),
                      ),
                  ],
                ),
              ),
              if (_wifi.networks.isEmpty)
                Padding(
                  padding: const EdgeInsets.all(16),
                  child: Text(
                    I18n.t(
                      context,
                      _wifi.scanning ? 'wifi_scanning' : 'wifi_none_found',
                    ),
                    style: TextStyle(color: colors.muted),
                  ),
                )
              else
                Material(
                  color: colors.surface,
                  child: Column(
                    children: [
                      for (final network in _wifi.networks) ...[
                        _NetworkTile(
                          network: network,
                          busy: _busySsid == network.ssid,
                          onTap: () => _join(network),
                          onForget: network.saved
                              ? () => _forget(network)
                              : null,
                        ),
                        Divider(height: 1, color: colors.lineSubtle),
                      ],
                    ],
                  ),
                ),
            ],
          ],
        );
      },
    );
  }
}

class _NetworkTile extends StatelessWidget {
  const _NetworkTile({
    required this.network,
    required this.busy,
    required this.onTap,
    required this.onForget,
  });

  final WifiNetwork network;
  final bool busy;
  final VoidCallback onTap;
  final VoidCallback? onForget;

  @override
  Widget build(BuildContext context) {
    final colors = context.workbenchColors;
    final detail = [
      if (network.inUse) I18n.t(context, 'wifi_connected'),
      if (!network.inUse && network.saved) I18n.t(context, 'wifi_saved'),
      I18n.t(context, network.secured ? 'wifi_secured' : 'wifi_open'),
    ].join(' · ');
    return ListTile(
      key: ValueKey('wifi-network-${network.ssid}'),
      minTileHeight: 60,
      onTap: onTap,
      onLongPress: onForget,
      leading: Stack(
        clipBehavior: Clip.none,
        children: [
          Icon(
            wifiBarsIcon(network.bars),
            color: network.inUse ? colors.action : colors.ink,
          ),
          if (network.secured)
            Positioned(
              right: -6,
              bottom: -4,
              child: Icon(Icons.lock_rounded, size: 12, color: colors.muted),
            ),
        ],
      ),
      title: Text(
        network.ssid,
        maxLines: 1,
        overflow: TextOverflow.ellipsis,
        style: TextStyle(
          fontWeight: network.inUse ? FontWeight.w600 : FontWeight.w500,
          color: network.inUse ? colors.actionText : colors.ink,
        ),
      ),
      subtitle: Text(
        detail,
        style: TextStyle(color: colors.muted, fontSize: 12),
      ),
      trailing: busy
          ? const CupertinoActivityIndicator(radius: 10)
          : network.inUse
          ? Icon(Icons.check_rounded, color: colors.action)
          : onForget != null
          ? IconButton(
              tooltip: I18n.t(context, 'wifi_forget'),
              style: IconButton.styleFrom(minimumSize: const Size.square(48)),
              onPressed: onForget,
              icon: Icon(Icons.more_horiz_rounded, color: colors.muted),
            )
          : null,
    );
  }
}

/// Small status-bar style Wi-Fi indicator for the kiosk screen.
class WifiStatusButton extends StatefulWidget {
  const WifiStatusButton({super.key, required this.onPressed});

  final VoidCallback onPressed;

  @override
  State<WifiStatusButton> createState() => _WifiStatusButtonState();
}

class _WifiStatusButtonState extends State<WifiStatusButton> {
  final _wifi = WifiManager.instance;

  @override
  void initState() {
    super.initState();
    _wifi.watch();
  }

  @override
  void dispose() {
    _wifi.unwatch();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: _wifi,
      builder: (context, _) {
        final status = _wifi.status;
        if (!status.supported) return const SizedBox.shrink();
        final icon = !status.radioOn || !status.connected
            ? Icons.wifi_off_rounded
            : wifiBarsIcon(
                WifiNetwork(
                  ssid: status.ssid,
                  signal: status.signal,
                  security: '',
                  inUse: true,
                  saved: true,
                ).bars,
              );
        return Padding(
          padding: const EdgeInsets.only(right: 8),
          child: IconButton(
            key: const ValueKey('kiosk-wifi-action'),
            tooltip: status.connected
                ? status.ssid
                : I18n.t(context, 'wifi_not_connected'),
            onPressed: widget.onPressed,
            style: IconButton.styleFrom(
              minimumSize: const Size.square(56),
              backgroundColor: const Color(0xff525252),
              foregroundColor: Colors.white,
              shape: const RoundedRectangleBorder(),
            ),
            icon: status.connecting
                ? const CupertinoActivityIndicator(
                    radius: 10,
                    color: Colors.white,
                  )
                : Icon(icon, size: 22),
          ),
        );
      },
    );
  }
}
