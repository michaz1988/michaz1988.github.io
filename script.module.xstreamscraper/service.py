import os, xbmc
from resources.lib import addonTools

# xStream legt seine pluginDB erst beim eigenen Start an: darauf warten (max. 3 Minuten), statt mit einem Fehler abzubrechen.
monitor = xbmc.Monitor()
db = addonTools.xstream_plugin_db()
waited = 0
while not os.path.exists(db) and waited < 180 and not monitor.abortRequested():
	monitor.waitForAbort(3)
	waited += 3
if os.path.exists(db):
	addonTools.repair()
