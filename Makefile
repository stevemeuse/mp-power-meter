# Single install recipe shared by the Debian (debian/rules) and RPM (mp-power-meter.spec) builds.
#   make install DESTDIR=/tmp/stage PREFIX=/usr
NAME       := mp-power-meter
VERSION    := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' power_meter/__init__.py)
PREFIX     ?= /usr/local
SYSCONFDIR ?= /etc
UNITDIR    ?= $(PREFIX)/lib/systemd/system
DESTDIR    ?=
PYTHON     ?= /usr/bin/python3
COMMON     ?= ../mp-common
APPDIR      = $(PREFIX)/share/$(NAME)
DISTFILES   = Makefile README.md LICENSE $(NAME) $(NAME).spec power_meter tests docs data debian .github images

.PHONY: all run install uninstall test dist deb rpm clean lint bump screenshots sync-common check-common

all:
	@:

run:
	$(PYTHON) -m power_meter

define launcher
	sed -e 's|@PYTHON@|$(PYTHON)|' -e 's|@APPDIR@|$(APPDIR)|' -e 's|@MODULE@|$(2)|' \
	    data/launcher.in > $(DESTDIR)$(PREFIX)/bin/$(1)
	chmod 755 $(DESTDIR)$(PREFIX)/bin/$(1)
endef

install:
	install -d $(DESTDIR)$(APPDIR)/power_meter $(DESTDIR)$(APPDIR)/docs $(DESTDIR)$(PREFIX)/bin \
	           $(DESTDIR)$(PREFIX)/share/applications $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps \
	           $(DESTDIR)$(PREFIX)/share/metainfo $(DESTDIR)$(PREFIX)/share/man/man1 \
	           $(DESTDIR)$(PREFIX)/share/man/man8 $(DESTDIR)$(UNITDIR) $(DESTDIR)$(SYSCONFDIR)/default
	install -m 644 power_meter/*.py $(DESTDIR)$(APPDIR)/power_meter/
	install -m 644 docs/USER_GUIDE.md $(DESTDIR)$(APPDIR)/docs/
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

# Shared files from mp-common (checked out next to this repo); see docs/MP-STYLE.md section 9.
sync-common:
	$(PYTHON) $(COMMON)/sync.py . power_meter

check-common:
	$(PYTHON) $(COMMON)/sync.py --check . power_meter

# make bump V=X.Y.Z NOTES=notes.txt: the version in all five places, with changelog entries
bump:
	$(PYTHON) $(COMMON)/bump.py . power_meter $(V) --notes $(NOTES)

lint:
	ruff check .

# README images, Dark theme, rendered offscreen against fake or dummy hardware
screenshots:
	$(PYTHON) tools/screenshots.py

# Everything built here (tarball, .deb, .rpm) lands in ./dist, never in the parent directory.
DISTDIR  := $(CURDIR)/dist
DEBVER   := $(shell dpkg-parsechangelog -S Version 2>/dev/null || echo $(VERSION))

# Source tarball (also usable directly with: rpmbuild -tb dist/mp-power-meter-X.Y.Z.tar.gz)
dist: clean
	mkdir -p $(DISTDIR)
	tar czf $(DISTDIR)/$(NAME)-$(VERSION).tar.gz --transform 's,^,$(NAME)-$(VERSION)/,' $(DISTFILES)
	@echo "Wrote dist/$(NAME)-$(VERSION).tar.gz"

# dpkg-buildpackage always writes to the parent directory; move this build's output into dist/.
deb:
	dpkg-buildpackage -us -uc -b
	mkdir -p $(DISTDIR)
	mv ../$(NAME)_$(DEBVER)_*.deb ../$(NAME)_$(DEBVER)_*.buildinfo ../$(NAME)_$(DEBVER)_*.changes $(DISTDIR)/
	@echo "Package written to dist/"

# rpmbuild's work tree goes in dist/rpmbuild (not ~/rpmbuild); the .rpm itself lands in dist/.
rpm: dist
	rpmbuild $(RPMBUILD_FLAGS) --define "_topdir $(DISTDIR)/rpmbuild" --define "_rpmdir $(DISTDIR)" \
	         --define "_rpmfilename %%{NAME}-%%{VERSION}-%%{RELEASE}.%%{ARCH}.rpm" \
	         -tb $(DISTDIR)/$(NAME)-$(VERSION).tar.gz
	rm -rf $(DISTDIR)/rpmbuild
	@echo "Package written to dist/"

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
