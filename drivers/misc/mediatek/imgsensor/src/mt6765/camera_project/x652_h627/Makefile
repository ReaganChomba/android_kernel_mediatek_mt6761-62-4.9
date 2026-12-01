# Kbuild starts a new make for this directory; project_drv is parent-local.
# Resolve the configured sensors against this project in the child make too.
x652_sensor_names := $(subst ",,$(CONFIG_CUSTOM_KERNEL_IMGSENSOR))
x652_project_sensors := $(foreach sensor,$(x652_sensor_names),\
	$(if $(wildcard $(srctree)/$(src)/$(sensor)/Makefile),$(sensor)/))
obj-y += $(x652_project_sensors)
obj-y += recovered/
obj-y += native_feature.o
