# Builds the SANE driver for the UMAX Astra 4700 and installs it next to the existing drivers.
#
#   make                  download the SANE source, apply the patches, build
#   sudo make install     install the driver and the access rule
#   sudo make install-tlp keep the power saving tool TLP away from the scanner
#   sudo make uninstall   remove everything again
#   make clean            delete the build folder

SANE_URL = https://gitlab.com/sane-project/backends.git
SANE_COMMIT = cc4baa30cff0eb678c9e013bb536d2256f3a17fd

# The folder with the SANE drivers differs between distributions. Set it by hand if the
# right one is not found: make install SANE_DIR=/some/folder
SANE_DIR := $(firstword $(wildcard /usr/lib64/sane /usr/lib/$(shell uname -m)-linux-gnu/sane \
	/usr/lib/sane))
CONFIG_DIR = /etc/sane.d
UDEV_DIR = /etc/udev/rules.d

JOBS := $(shell nproc)
DRIVER = build/libsane-astra4700.so.1
PATCHES = sane-astra4700.patch separate-backend.patch

all: $(DRIVER)

build/source/.patched: $(PATCHES)
	rm -rf build
	mkdir -p build/source
	git -C build/source init -q
	git -C build/source fetch -q --depth 1 $(SANE_URL) $(SANE_COMMIT)
	git -C build/source checkout -q FETCH_HEAD
	git -C build/source apply $(PATCHES:%=$(CURDIR)/%)
	touch $@

build/source/configure: build/source/.patched
	cd build/source && ./autogen.sh
	touch $@

build/sane/Makefile: build/source/configure
	mkdir -p build/sane
	cd build/sane && BACKENDS=genesys ../source/configure --prefix=/usr --sysconfdir=/etc \
		--localstatedir=/var --disable-static --disable-locking --without-snmp --without-avahi \
		CFLAGS=-O2 CXXFLAGS="-O2 -fno-gnu-unique" LDFLAGS="-Wl,--as-needed -Wl,-Bsymbolic"

$(DRIVER): build/sane/Makefile
	$(MAKE) -j$(JOBS) -C build/sane/lib
	$(MAKE) -j$(JOBS) -C build/sane/sanei
	$(MAKE) -j$(JOBS) -C build/sane/backend libsane-genesys.la
	strip --strip-unneeded -o $@ build/sane/backend/.libs/libsane-genesys.so.1

# Does not build anything, so that nothing in the build folder belongs to root
install:
	@test -f $(DRIVER) || { echo "Run 'make' first, without sudo."; exit 1; }
	@test -n "$(SANE_DIR)" || { echo "SANE is not installed, or set SANE_DIR."; exit 1; }
	install -D -m755 $(DRIVER) $(DESTDIR)$(SANE_DIR)/libsane-astra4700.so.1
	install -D -m644 driver/astra4700.conf $(DESTDIR)$(CONFIG_DIR)/astra4700.conf
	install -D -m644 driver/dll.d/astra4700 $(DESTDIR)$(CONFIG_DIR)/dll.d/astra4700
	install -D -m644 driver/60-astra4700.rules $(DESTDIR)$(UDEV_DIR)/60-astra4700.rules
	-test -n "$(DESTDIR)" || udevadm control --reload
	@echo "Installed. Now switch the scanner off, wait 10 seconds and switch it on again."

install-tlp:
	install -D -m644 driver/10-astra4700.conf $(DESTDIR)/etc/tlp.d/10-astra4700.conf
	-test -n "$(DESTDIR)" || tlp start

uninstall:
	rm -f $(DESTDIR)$(SANE_DIR)/libsane-astra4700.so.1 $(DESTDIR)$(CONFIG_DIR)/astra4700.conf \
		$(DESTDIR)$(CONFIG_DIR)/dll.d/astra4700 $(DESTDIR)$(UDEV_DIR)/60-astra4700.rules \
		$(DESTDIR)/etc/tlp.d/10-astra4700.conf

clean:
	rm -rf build

.PHONY: all install install-tlp uninstall clean
