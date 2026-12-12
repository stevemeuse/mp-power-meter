# Fallbacks so the package also builds where systemd-rpm-macros is missing.
%{!?_unitdir:%global _unitdir %{_prefix}/lib/systemd/system}

Name:           mp-power-meter
Version:        0.1.0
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
* Fri Dec 11 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 0.1.0-1
- First release: mp-power-meterd shares an LP-100A over TCP (raw protocol passthrough, daemon-side polling); Qt6 window and command-line client reading the meter directly or through the daemon; CSV logging.
