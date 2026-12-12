# Single install recipe shared by the Debian (debian/rules) and RPM (mp-power-meter.spec) builds.
#   make install DESTDIR=/tmp/stage PREFIX=/usr
NAME       := mp-power-meter
VERSION    := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' power_meter/__init__.py)
PREFIX     ?= /usr/local
SYSCONFDIR ?= /etc
UNITDIR    ?= $(PREFIX)/lib/systemd/system
DESTDIR    ?=
PYTHON     ?= /usr/bin/python3
APPDIR      = $(PREFIX)/share/$(NAME)
DISTFILES   = Makefile README.md LICENSE $(NAME).spec power_meter tests data debian .github images

.PHONY: all install uninstall test dist deb rpm clean

all:
	@:

define launcher
	sed -e 's|@PYTHON@|$(PYTHON)|' -e 's|@APPDIR@|$(APPDIR)|' -e 's|@MODULE@|$(2)|' \
	    data/launcher.in > $(DESTDIR)$(PREFIX)/bin/$(1)
	chmod 755 $(DESTDIR)$(PREFIX)/bin/$(1)
endef

install:
	install -d $(DESTDIR)$(APPDIR)/power_meter $(DESTDIR)$(PREFIX)/bin \
	           $(DESTDIR)$(PREFIX)/share/applications $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps \
	           $(DESTDIR)$(PREFIX)/share/metainfo $(DESTDIR)$(PREFIX)/share/man/man1 \
	           $(DESTDIR)$(PREFIX)/share/man/man8 $(DESTDIR)$(UNITDIR) $(DESTDIR)$(SYSCONFDIR)/default
	install -m 644 power_meter/*.py $(DESTDIR)$(APPDIR)/power_meter/
	install -m 644 data/$(NAME).svg $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/
	install -m 644 data/$(NAME).desktop $(DESTDIR)$(PREFIX)/share/applications/
	install -m 644 data/$(NAME).metainfo.xml $(DESTDIR)$(PREFIX)/share/metainfo/
	install -m 644 data/$(NAME).1 $(DESTDIR)$(PREFIX)/share/man/man1/
	install -m 644 data/mp-power-meterd.8 $(DESTDIR)$(PREFIX)/share/man/man8/
	echo '.so man1/$(NAME).1' > $(DESTDIR)$(PREFIX)/share/man/man1/$(NAME)-cli.1
	install -m 644 data/mp-power-meterd.service $(DESTDIR)$(UNITDIR)/
	sed -i 's|/usr/bin/mp-power-meterd|$(PREFIX)/bin/mp-power-meterd|' $(DESTDIR)$(UNITDIR)/mp-power-meterd.service
	install -m 644 data/mp-power-meterd.default $(DESTDIR)$(SYSCONFDIR)/default/mp-power-meterd
	$(call launcher,$(NAME),power_meter)
	$(call launcher,$(NAME)-cli,power_meter.cli)
	$(call launcher,mp-power-meterd,power_meter.daemon)

uninstall:
	rm -rf $(DESTDIR)$(APPDIR)
	rm -f $(DESTDIR)$(PREFIX)/bin/$(NAME) $(DESTDIR)$(PREFIX)/bin/$(NAME)-cli $(DESTDIR)$(PREFIX)/bin/mp-power-meterd \
	      $(DESTDIR)$(PREFIX)/share/applications/$(NAME).desktop \
	      $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/$(NAME).svg \
	      $(DESTDIR)$(PREFIX)/share/metainfo/$(NAME).metainfo.xml \
	      $(DESTDIR)$(PREFIX)/share/man/man1/$(NAME).1 $(DESTDIR)$(PREFIX)/share/man/man1/$(NAME)-cli.1 \
	      $(DESTDIR)$(PREFIX)/share/man/man8/mp-power-meterd.8 $(DESTDIR)$(UNITDIR)/mp-power-meterd.service
	@echo "Left $(DESTDIR)$(SYSCONFDIR)/default/mp-power-meterd in place (your settings)."

test:
	QT_QPA_PLATFORM=offscreen $(PYTHON) -m unittest discover -s tests -t . -v

# Source tarball (also usable directly with: rpmbuild -tb mp-power-meter-X.Y.Z.tar.gz)
dist: clean
	tar czf ../$(NAME)-$(VERSION).tar.gz --transform 's,^,$(NAME)-$(VERSION)/,' $(DISTFILES)
	@echo "Wrote ../$(NAME)-$(VERSION).tar.gz"

deb:
	dpkg-buildpackage -us -uc -b
	@echo "Package written to the parent directory (../$(NAME)_$(VERSION)_all.deb)"

rpm: dist
	rpmbuild $(RPMBUILD_FLAGS) -tb ../$(NAME)-$(VERSION).tar.gz

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
