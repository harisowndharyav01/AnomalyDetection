include Makefile.inc

NOW = $(shell date +"%Y-%m-%d(%H:%M:%S %z)")

# Extra destination directories
PKGDIR = ./output/pkg/

# targets
all:
	$(MAKE) -C src all

clean:
	$(MAKE) -C src clean

install: all
	$(INSTALL) -D -p -m 0644 odl/anomaly-detection.odl $(DEST)/etc/amx/anomaly-detection/anomaly-detection.odl
	$(INSTALL) -D -p -m 0644 odl/anomaly_detection_definition.odl $(DEST)/etc/amx/anomaly-detection/anomaly_detection_definition.odl
	$(INSTALL) -D -p -m 0644 odl/anomaly_detection_defaults.odl $(DEST)/etc/amx/anomaly-detection/anomaly_detection_defaults.odl
	$(INSTALL) -D -p -m 0644 odl/anomaly_detection_mapping.odl $(DEST)/etc/amx/tr181-device/extensions/01_device-anomaly-detection_mapping.odl
	$(INSTALL) -D -p -m 0644 output/object/anomaly-detection.so $(DEST)/usr/lib/amx/anomaly-detection/anomaly-detection.so
	$(INSTALL) -d -m 0755 $(DEST)$(BINDIR)
	ln -sfr $(DEST)$(BINDIR)/amxrt $(DEST)$(BINDIR)/anomaly-detection
	# Any bash scripts can be included below
	$(INSTALL) -D -p -m 0755 scripts/anomaly-detection.sh $(DEST)$(INITDIR)/anomaly-detection

package: all
	$(INSTALL) -D -p -m 0644 odl/anomaly-detection.odl $(PKGDIR)/etc/amx/anomaly-detection/anomaly-detection.odl
	$(INSTALL) -D -p -m 0644 odl/anomaly_detection_definition.odl $(PKGDIR)/etc/amx/anomaly-detection/anomaly_detection_definition.odl
	$(INSTALL) -D -p -m 0644 odl/anomaly_detection_defaults.odl $(PKGDIR)/etc/amx/anomaly-detection/anomaly_detection_defaults.odl
	$(INSTALL) -D -p -m 0644 odl/anomaly_detection_mapping.odl $(PKGDIR)/etc/amx/tr181-device/extensions/0_device-anomaly-detection_mapping.odl
	$(INSTALL) -D -p -m 0644 output/object/anomaly-detection.so $(PKGDIR)/usr/lib/amx/anomaly-detection/anomaly-detection.so
	$(INSTALL) -d -m 0755 $(PKGDIR)$(BINDIR)
	rm -f $(PKGDIR)$(BINDIR)/anomaly-detection
	ln -sfr $(PKGDIR)$(BINDIR)/amxrt $(PKGDIR)$(BINDIR)/anomaly-detection
	cd $(PKGDIR) && $(TAR) -czvf ../anomaly-detection-$(VERSION).tar.gz .
	cp $(PKGDIR)../anomaly-detection-$(VERSION).tar.gz .
	make -C packages

doc:
	$(eval ODLFILES += odl/anomaly-detection.odl)
	$(eval ODLFILES += odl/anomaly_detection_definition.odl)

test:
	$(MAKE) -C test run
	$(MAKE) -C test coverage