include $(TOPDIR)/rules.mk

PKG_NAME:=AnomalyDetection
PKG_VERSION:=1.0
PKG_RELEASE:=1
COMPONENT:=anomaly-detection
SHORT_DESCRIPTION:=Anomaly Detection feature
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-v0.$(PKG_VERSION)
SOURCE_DIR:=$(CURDIR)/src

include $(INCLUDE_DIR)/package.mk
include $(TOPDIR)/package/tinno/tinno.mk

define Package/$(PKG_NAME)
	SECTION:=tinno
	CATEGORY:=$(TINNO_SOFTWARE_CATEGORY)
	SUBMENU:=$(TINNO_APPLICATIONS)
	TITLE:=$(SHORT_DESCRIPTION)
	DEPENDS += +libamxc +libamxp +libamxd +libamxo +amxrt +libsahtrace
	MENU:=1
endef

define Package/$(PKG_NAME)/description
	Implementation of Anomaly Detection mechanisms and resource logging.
endef

define SAHInit/Install
	install -d $(PKG_INSTALL_DIR)/etc/rc.d/
	ln -sfr $(PKG_INSTALL_DIR)/etc/init.d/$(COMPONENT) $(PKG_INSTALL_DIR)/etc/rc.d/S$(CONFIG_SAH_AMX_ANOMALY_DETECTION_ORDER)$(COMPONENT) || true
	ln -sfr $(PKG_INSTALL_DIR)/etc/init.d/$(COMPONENT) $(PKG_INSTALL_DIR)/etc/rc.d/K$(CONFIG_SAH_AMX_ANOMALY_DETECTION_ORDER)$(COMPONENT) || true
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
	# Copy standard sources to root of build dir so make finds makefile
	cp -r ./src/* $(PKG_BUILD_DIR)/
	# Copy additional folders
	cp -r ./files $(PKG_BUILD_DIR)/files/
endef

define Build/Compile
	$(call Build/Compile/Default, \
		STAGINGDIR=$(STAGING_DIR) \
		CONFIGDIR=$(STAGING_DIR) \
		PKG_CONFIG_PATH=$(STAGING_DIR)/usr/lib/pkgconfig \
		LIBDIR=/usr/lib \
		INSTALL_LIB_DIR=/lib \
		INSTALL_BIN_DIR=/bin \
		RAW_VERSION=$(PKG_VERSION) \
		HARDCO_HAL_DIR=$(STAGING_DIR)/usr/include \
		CONFIG_SAH_AMX_ANOMALY_DETECTION_ORDER=$(CONFIG_SAH_AMX_ANOMALY_DETECTION_ORDER))
endef

define Build/Install
	$(call Build/Install/Default, \
		install INSTALL=install D=$(PKG_INSTALL_DIR) \
		DEST=$(PKG_INSTALL_DIR) \
		STAGINGDIR=$(STAGING_DIR) \
		CONFIGDIR=$(STAGING_DIR) \
		PV=$(PKG_VERSION) \
		PKG_CONFIG_LIBDIR=$(STAGING_DIR)/usr/lib/pkgconfig \
		LIBDIR=/usr/lib \
		INSTALL_LIB_DIR=/lib \
		INSTALL_BIN_DIR=/bin \
		RAW_VERSION=$(PKG_VERSION) \
		HARDCO_HAL_DIR=$(STAGING_DIR)/usr/include \
		CONFIG_SAH_AMX_ANOMALY_DETECTION_ORDER=$(CONFIG_SAH_AMX_ANOMALY_DETECTION_ORDER))
	$(call SAHInit/Install)
endef

define Build/InstallDev
	$(call Build/Install/Default, \
		install INSTALL=install D=$(STAGING_DIR) \
		DEST=$(STAGING_DIR) \
		STAGINGDIR=$(STAGING_DIR) \
		CONFIGDIR=$(STAGING_DIR) \
		PV=$(PKG_VERSION) \
		PKG_CONFIG_LIBDIR=$(STAGING_DIR)/usr/lib/pkgconfig \
		LIBDIR=/usr/lib \
		INSTALL_LIB_DIR=/lib \
		INSTALL_BIN_DIR=/bin \
		RAW_VERSION=$(PKG_VERSION) \
		HARDCO_HAL_DIR=$(STAGING_DIR)/usr/include \
		CONFIG_SAH_AMX_ANOMALY_DETECTION_ORDER=$(CONFIG_SAH_AMX_ANOMALY_DETECTION_ORDER))
endef

define Package/$(PKG_NAME)/install
	# Install standard C application/ODL from Install step
	$(INSTALL_DIR) $(1)/etc/config/anomaly-detection/odl
	$(CP) $(PKG_INSTALL_DIR)/* $(1)/ || true

	# Install Python scripts and README
	$(INSTALL_DIR) $(1)/etc/AI-agent/AnomalyDetection/python_scripts
	$(CP) $(SOURCE_DIR)/scripts/*.py $(1)/etc/AI-agent/AnomalyDetection/python_scripts/ || true
	$(CP) $(SOURCE_DIR)/scripts/*.md $(1)/etc/AI-agent/AnomalyDetection/python_scripts/ || true
	# Install init scripts
	$(INSTALL_DIR) $(1)/etc/init.d
	find $(1) -name '*.a' -exec rm -f {} \; || true
	find $(1) -name '*.h' -exec rm -f {} \; || true
	find $(1) -name '*.pc' -exec rm -f {} \; || true
endef

define Package/$(PKG_NAME)/config
	source "$(SOURCE)/Config.in"
endef

$(eval $(call BuildPackage,$(PKG_NAME)))