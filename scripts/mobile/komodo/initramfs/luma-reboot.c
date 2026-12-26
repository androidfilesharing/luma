// SPDX-License-Identifier: Apache-2.0
// Debug-only reboot helper: busybox reboot cannot pass a restart command.
// Pixel ABL reads the command through nvmem-reboot-mode (bootloader,
// fastboot, recovery). Built only into --debug boot images.
#define _GNU_SOURCE
#include <linux/reboot.h>
#include <stdio.h>
#include <sys/syscall.h>
#include <unistd.h>

int main(int argc, char **argv)
{
	sync();
	if (argc > 1 && argv[1][0] != '\0') {
		if (syscall(SYS_reboot, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2,
			    LINUX_REBOOT_CMD_RESTART2, argv[1]) < 0) {
			perror("reboot");
			return 1;
		}
		return 0;
	}
	if (syscall(SYS_reboot, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2,
		    LINUX_REBOOT_CMD_RESTART, 0) < 0) {
		perror("reboot");
		return 1;
	}
	return 0;
}
