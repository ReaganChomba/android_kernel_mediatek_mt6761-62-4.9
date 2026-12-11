MTK_PLATFORM := $(subst ",,$(CONFIG_MTK_PLATFORM))
ifneq ($(MTK_PLATFORM),mt6765)
$(error X652 MET requires the MT6765 platform)
endif
MET_ROOT_DIR := $(srctree)/drivers/misc/mediatek/met_drv/x652
MET_COMMON_DIR := $(MET_ROOT_DIR)/common
MET_PLF_DIR := $(MET_ROOT_DIR)/mt6765
include $(MET_COMMON_DIR)/Kbuild
