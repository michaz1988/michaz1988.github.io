#!/usr/bin/python
# -*- coding: utf-8 -*-
import os, re, sys
from resources.lib.strings import L

import xbmc, xbmcgui
from urllib.parse import unquote_plus
from urllib.request import urlopen
from xbmcvfs import translatePath

monitor = xbmc.Monitor()
home_path = os.path.join(translatePath('special://home'),'addons')

repository_path_array=[]
for dirname in os.listdir(home_path):
    if os.path.isdir(os.path.join(home_path,dirname)) and 'repository' in str(dirname):
        repository_path_array.append(os.path.join(home_path,dirname))

filesCount =float(0)		
filesCount += float(len(repository_path_array))
count = 0

dp = xbmcgui.DialogProgress()
dp.create('TOOLS',L(30233))
update = int(0)
dp.update(update)

if monitor.waitForAbort(1.5):
    sys.exit(0)

output = ''
http_code_array = [L(30106), L(30107), L(30108), L(30109), L(30110), L(30111), L(30112), L(30113), L(30114), L(30115), L(30116), L(30117), L(30118), L(30119), L(30120), L(30121), L(30122), L(30123), L(30124), L(30125), L(30126), L(30127), L(30128), L(30129), L(30130), L(30131), L(30132), L(30133), L(30134), L(30135), L(30136), L(30137), L(30138), L(30139), L(30140), L(30141), L(30142), L(30143), L(30144), L(30145), L(30146), L(30147), L(30148), L(30149), L(30150), L(30151), L(30152), L(30153), L(30154), L(30155), L(30156), L(30157), L(30158), L(30159), L(30160), L(30161), L(30162), L(30163), L(30164), L(30165), L(30166), L(30167), L(30168)]
for repository_path in repository_path_array:

    xml_path = os.path.join(repository_path,'addon.xml')
    xml_content = open(xml_path, encoding="utf-8").read()

    for name,url in re.findall(r'<addon[^<>]*>[\s\S].*?name="(.*?)">*?[^<>]*>[\s\S]*?<info[^<>].*?>(.*?)<\/info>',xml_content,re.DOTALL):

        try:

            request = urlopen(unquote_plus(url))
            status_code = str(request.getcode())

            if any(status_code in s for s in http_code_array):

                for http_code in http_code_array:
                    if status_code in http_code:
                        dp.update(update,L(30234)+unquote_plus(name)+'\n'+unquote_plus(http_code))
                        output += unquote_plus(name) +' = ' + unquote_plus(http_code)  + '\n'

            else:
                dp.update(update,L(30234)+unquote_plus(name)+'\n'+unquote_plus(http_code))
                output += unquote_plus(name) +L(30236) + str(status_code)  + ' ))[/COLOR]\n'

        except :
            dp.update(update,L(30235)+unquote_plus(name)+'\n'+unquote_plus(http_code))
            output += unquote_plus(name) +' = '+ unquote_plus(http_code)  + '\n'

    count += 1
    update = int(count / filesCount * 100)
    dp.update(update)
    if dp.iscanceled():
        dp.close()
        sys.exit(0)

dp.close()
if monitor.waitForAbort(1):
    sys.exit(0)
xbmcgui.Dialog().textviewer('REPO TESTER',output)
