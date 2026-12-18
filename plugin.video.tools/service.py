# -*- coding: utf-8 -*-
"""One-time startup maintenance checks for plugin.video.tools."""

import xbmc
from resources.lib.strings import L

from resources.lib import thumbnail_cleanup


if __name__ == '__main__':
	try:
		thumbnail_cleanup.check_at_startup()
	except Exception as error:
		xbmc.log(
			L(30169) % error,
			xbmc.LOGERROR,
		)
