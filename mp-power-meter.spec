# Fallbacks so the package also builds where systemd-rpm-macros is missing.
%{!?_unitdir:%global _unitdir %{_prefix}/lib/systemd/system}

Name:           mp-power-meter
Version:        0.4.0
Release:        1%{?dist}
Summary:        RF power and SWR from a TelePost LP-100A wattmeter
License:        GPL-3.0-or-later
URL:            https://github.com/stevemeuse/mp-power-meter
Source0:        %{url}/archive/v%{version}/%{name}-%{version}.tar.gz
BuildArch:      noarch
Packager:       Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com>

BuildRequires:  make
BuildRequires:  python3
BuildRequires:  systemd-rpm-macros
Requires:       python3
%if 0%{?suse_version}
Requires:       python3-PyQt6
Requires:       python3-pyserial
%else
Requires:       python3-pyqt6
Requires:       python3-pyserial
%endif

%description
MP Power Meter reads a TelePost LP-100A digital vector wattmeter and shows
forward and reflected power, SWR, peak and average power and a strip chart,
and records readings to CSV. A command-line client does the same from a
terminal or script. The mp-power-meterd daemon owns the meter's serial port
and shares it with any number of clients over TCP.

%prep
%autosetup

%build
# Nothing to build: pure Python.

%install
make install DESTDIR=%{buildroot} PREFIX=%{_prefix} SYSCONFDIR=%{_sysconfdir} \
     UNITDIR=%{_unitdir} PYTHON=%{__python3}
%if %{defined py_byte_compile}
%py_byte_compile %{__python3} %{buildroot}%{_datadir}/%{name}
%endif

%if %{defined systemd_post}
%post
%systemd_post mp-power-meterd.service

%preun
%systemd_preun mp-power-meterd.service

%postun
%systemd_postun_with_restart mp-power-meterd.service
%endif

%files
%license LICENSE
%doc README.md
%{_bindir}/%{name}
%{_bindir}/%{name}-cli
%{_bindir}/mp-power-meterd
%{_datadir}/%{name}/
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg
%{_datadir}/metainfo/%{name}.metainfo.xml
%{_mandir}/man1/%{name}.1*
%{_mandir}/man1/%{name}-cli.1*
%{_mandir}/man8/mp-power-meterd.8*
%{_unitdir}/mp-power-meterd.service
%config(noreplace) %{_sysconfdir}/default/mp-power-meterd

%changelog
* Sun Dec 20 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.4.0-1
- New --profile NAME option: runs a second copy with its own settings (another meter). The window title ends with [NAME]; see the user guide.

* Sun Dec 20 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.3.0-1
- Update check: once a day MP Power Meter asks GitHub for a newer release and offers to download it (Help > Check for updates…; turn it off in Setup).
- Dark title bar stays dark when Always on top is turned on or off (Linux, X11).

* Fri Dec 18 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.2.1-1
- Windows and macOS: fixed a crash that could happen when the theme changed or a window closed.

* Fri Dec 18 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.2.0-1
- New trial downloads of the window for Windows (zip) and Apple Silicon Macs (.dmg); the README explains how to install them. The daemon and the CLI stay Linux tools.

* Fri Dec 18 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.12-1
- The window title now starts with the app name: "MP Power Meter — <connection>".

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.11-1
- New user guide: Help > User guide (F1).
- The About box now gives the author, the project page and where to report problems.
- mp-power-meter --help lists the options.
- The window icon now also shows when running from the source tree.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.10-1
- New theme option (View > Theme or Setup): System, Light or Dark menus, dialogs and title bar.
* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.9-1
- The Alarm off button turns soft red while the SWR alarm is off; click it again to turn the alarm back on.
- The Small layout shows a red dot beside the connection dot while the SWR alarm is off.
* Tue Dec 15 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.8-1
- New Alarm off button (Full and Meter only layouts) turns the meter's SWR alarm off.
* Tue Dec 15 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.7-1
- The CLI, --json and CSV show the meter's power range (High, Mid, Low) and SWR alarm set point.
- The docs say plainly that only the TelePost LP-100A is supported.
* Sat Dec 12 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.6-1
- The status bar in the Full and Meter only layouts is dark to match the window.
* Fri Dec 11 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.5-1
- Debian packaging fix only (upgrades now restart an enabled mp-power-meterd); no change to the RPM.
* Fri Dec 11 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.4-1
- Shows the meter's Peak/Average/Tune Up setting: a PK/AVG/TUNE box in the window, the meter's own w / W / T letter under the dot in Small, and in the CLI, JSON and CSV.
- R and X (from |Z| and phase) next to |Z| and Phase in the Full layout.
- Works with the meter's Z / R / PH / X screen, where the meter freezes its power readings: transmitting shows N/A for forward and reflected power, with SWR and impedance live, and no longer looks like a stuck hold.
- Shows 0 W as soon as you unkey, not ~2 s later when the meter's own hold ends.
* Fri Dec 11 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.3-1
- Picks up where you left off, like MP Rotor Control: window position and size (and maximized), recent strip-chart and peak/average data, and CSV recording if it was on at quit.
- Small layout: when the meter or the connection goes away, the last forward, reflected and SWR values stay but turn grey, and a dot shows the state (green live, amber no data from the meter, red not connected); hover it for the reason.
- mp-power-meterd now shuts down cleanly with clients connected, and clients see the connection close.
* Fri Dec 11 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.2-1
- View menu layouts: Full (everything), Meter only (read-out and bar meters, no chart or detail boxes) and Small (a compact strip of forward power, reflected power and SWR). Ctrl+Shift+1/2/3, or right-click the window.
- Each layout remembers its own window size, and the last layout is restored at start-up.
* Fri Dec 11 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.1-1
- New look matching MP Rotor Control: dark canvas, translucent rounded panels, big orange/cyan read-outs, pill buttons and preset-style read-out boxes.
- Live / Peak / Avg buttons choose the big forward-power read-out; Clear and Rec buttons beside them (Rec turns red while recording to CSV).
- The strip chart has rotor-style dashed grid lines and a filled forward-power trace.
- The Meter menu is now Main, as in MP Rotor Control; the status bar shows Connected / Not connected in green or red.
* Fri Dec 11 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.0-1
- First release: mp-power-meterd shares an LP-100A over TCP (raw protocol passthrough, daemon-side polling); Qt6 window and command-line client reading the meter directly or through the daemon; CSV logging.
