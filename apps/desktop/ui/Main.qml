import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Controls.Material
import QtQuick.Effects
import "components" as Mb
import "downloads" as Dl

ApplicationWindow {
 id:w; width:1180;height:760;minimumWidth:900;minimumHeight:620;visible:true;title:"MusicBox";color:musicbox.darkMode?"#000":Mb.Theme.adaptiveColor("#F3F5F8")
 Material.theme:musicbox.darkMode?Material.Dark:Material.Light;Material.accent:accent
 readonly property color modalDim:musicbox.darkMode?"#AA000000":Mb.Theme.adaptiveColor("#66101520")
 readonly property var sortModes:["default","title","artist","recent","plays","duration"]
 function sortLabel(mode,asc){switch(mode){case "title":return asc?qsTr("Título A–Z"):qsTr("Título Z–A");case "artist":return asc?qsTr("Artista A–Z"):qsTr("Artista Z–A");case "recent":return asc?qsTr("Más recientes"):qsTr("Más antiguas");case "plays":return asc?qsTr("Más escuchadas"):qsTr("Menos escuchadas");case "duration":return asc?qsTr("Más cortas"):qsTr("Más largas");default:return asc?qsTr("Orden original"):qsTr("Orden inverso")}}
 property int page:0;property bool expanded:false;property bool advanced:false;property string libraryFilter:"songs";property string libraryFolder:"";property string libraryPlaylist:"";property color panel:Mb.Theme.panel;property color card:Mb.Theme.card;property color fg:musicbox.darkMode?"#FFFFFF":Mb.Theme.adaptiveColor("#111318");property color muted:musicbox.darkMode?Mb.Theme.adaptiveColor("#8E8E93"):Mb.Theme.adaptiveColor("#667085");property color accent:Mb.Theme.accent;property color line:Mb.Theme.line
 property real splashPhase:0
 property real splashIntro:0
 property bool splashVisible:true
 property bool collectionAnimating:false
 property int pendingCollectionDirection:0
 property string pendingCollectionKind:""
 property string pendingCollectionName:""
 property bool synchronizingLibrarySearch:false
 property bool sideLyricsOpen:false
 property bool sideQueueOpen:false
 property int sidePlayerDragWidth:-1
 onExpandedChanged:{if(expanded){if(lyricsDrawer.opened)lyricsDrawer.close();if(queueDrawer.opened)queueDrawer.close();musicbox.lyrics.setOpen(musicbox.lyricsShown)}else musicbox.lyrics.setOpen(w.sideLayout?w.sideLyricsOpen:lyricsDrawer.opened)}
 function toggleQueuePanel(){if(w.sideLayout&&!w.expanded){w.sideQueueOpen=!w.sideQueueOpen;if(w.sideQueueOpen){w.sideLyricsOpen=false;musicbox.lyrics.setOpen(false)}}else{if(queueDrawer.opened)queueDrawer.close();else queueDrawer.open()}}

 Menu {
  id: playlistActionsMenu
  property var playlist
  function openFor(anchor, name) {
   var playlists = musicbox.playlists
   for (var i = 0; i < playlists.length; i++) {
    if (playlists[i].name === name) {
     playlist = playlists[i]
     popup(anchor, 0, anchor.height + 4)
     return
    }
   }
  }
  margins: 12
  background: Rectangle { implicitWidth: 240; radius: 14; color: w.panel; border.width: 1; border.color: w.line }
  ActionItem {
   text: qsTr("Configurar playlist")
   iconSource: "icons/settings.svg"
   onTriggered: playlistSettingsDialog.openFor(playlistActionsMenu.playlist)
  }
  ActionItem {
   text: qsTr("Compartir playlist (CSV)")
   iconSource: "icons/external.svg"
   onTriggered: {
    var name = playlistActionsMenu.playlist.name
    Qt.callLater(function() { musicbox.exportPlaylist(name) })
   }
  }
 }
 // Menú «⋯» de la cabecera de la biblioteca (sin playlist abierta).
 Menu {
  id: libraryActionsMenu
  margins: 12
  background: Rectangle { implicitWidth: 240; radius: 14; color: w.panel; border.width: 1; border.color: w.line }
  ActionItem {
   objectName: "importLinkButton"
   text: qsTr("Importar playlists")
   iconSource: "icons/playlist.svg"
   onTriggered: importLinkDialog.openFor("")
  }
 }
 onWidthChanged:{if(width<1050&&musicbox.sidebarExpanded)musicbox.toggleSidebar()}
 Component.onCompleted:{
  if(width<1050&&musicbox.sidebarExpanded)musicbox.toggleSidebar()
  // Vuelve a la pantalla donde se dejó (inicio, biblioteca, playlist o carpeta abierta).
  var view=musicbox.sessionView
  if(view&&view.page!==undefined){
   libraryFilter=view.filter||"songs";libraryPlaylist=view.playlist||"";libraryFolder=view.folder||"";page=view.page
   // El backend también debe abrir la colección: sin esto el título la muestra pero la lista queda en 0 canciones.
   musicbox.setLibraryFilter(libraryFilter)
   if(libraryPlaylist!=="")musicbox.setLibraryPlaylist(libraryPlaylist)
   else if(libraryFolder!=="")musicbox.setLibraryFolder(libraryFolder)
   viewReady=true
  }else viewReady=true
 }
 property bool viewReady:false
 onPageChanged:if(viewReady)viewSaver.restart()
 onLibraryFilterChanged:if(viewReady)viewSaver.restart()
 onLibraryPlaylistChanged:if(viewReady){viewSaver.restart();Qt.callLater(libraryList.resetHeader)}
 onLibraryFolderChanged:if(viewReady){viewSaver.restart();Qt.callLater(libraryList.resetHeader)}
 Timer{id:viewSaver;interval:500;onTriggered:musicbox.saveView(w.page,w.libraryFilter,w.libraryPlaylist,w.libraryFolder)}
 function linkCount(text){return text.split(/\r?\n/).filter(function(x){return x.trim().length>0}).length}
 function clock(ms){var s=Math.max(0,Math.floor(ms/1000));return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")}
 function collectionKind(){return libraryPlaylist!==""?"playlist":(libraryFolder!==""?"folder":"")}
 function collectionName(){return libraryPlaylist!==""?libraryPlaylist:libraryFolder}
 function collectionNames(kind){var source=kind==="playlist"?musicbox.visiblePlaylists:musicbox.folders;var names=[];for(var i=0;i<source.length;i++)names.push(source[i].name);return names}
 function adjacentCollection(direction){var names=collectionNames(collectionKind());var index=names.indexOf(collectionName());var next=index+direction;return index>=0&&next>=0&&next<names.length?names[next]:""}
 function openLibraryCollection(kind,name){
  if(!name)return
  librarySearch.clear()
  if(kind==="playlist"){
   libraryFilter="playlists";libraryFolder="";libraryPlaylist=name
   musicbox.setLibraryPlaylist(name)
  }else{
   libraryFilter="folders";libraryPlaylist="";libraryFolder=name
   musicbox.setLibraryFolder(name)
  }
 }
 function closeLibraryCollection(){
  if(libraryPlaylist!==""){libraryPlaylist="";musicbox.setLibraryPlaylist("")}
  if(libraryFolder!==""){libraryFolder="";musicbox.setLibraryFolder("")}
 }
 function locateCurrentSong(){
  if(Object.keys(musicbox.currentTrack).length===0)return
  page=1
  synchronizingLibrarySearch=true
  librarySearch.clear()
  synchronizingLibrarySearch=false
  var index=musicbox.locateCurrentTrack()
   var location=musicbox.libraryLocation
   libraryFilter=location.filter;libraryFolder=location.folder;libraryPlaylist=location.playlist
  Qt.callLater(function(){
   if(index>=0){
    libraryList.positionViewAtIndex(index,ListView.Center)
    libraryList.currentIndex=index
    return
   }
   queueDrawer.open()
  })
 }
 function navigateAdjacentCollection(direction){
  if(collectionAnimating)return false
  var target=adjacentCollection(direction)
  if(!target)return false
  pendingCollectionDirection=direction
  pendingCollectionKind=collectionKind()
  pendingCollectionName=target
  collectionSlide.start()
  return true
 }

 component AppDialog:Mb.ThemedDialog {backdropSource:applicationContent}
 component Heading:Label{font.pixelSize:22;font.bold:true;color:w.fg}
 component MarqueeLabel:Item{
  id:marqueeRoot
  property alias text:marqueeText.text
  property alias color:marqueeText.color
  property alias font:marqueeText.font
  readonly property bool overflowing:marqueeText.implicitWidth>width
  implicitHeight:marqueeText.implicitHeight
  clip:true
  onWidthChanged:marqueeAnimation.restartIfNeeded()
  onTextChanged:marqueeAnimation.restartIfNeeded()
  Text{id:marqueeText;anchors.verticalCenter:parent.verticalCenter;x:0;elide:Text.ElideNone;renderType:Text.NativeRendering}
  SequentialAnimation{
   id:marqueeAnimation
   running:marqueeRoot.visible&&marqueeRoot.overflowing
   loops:Animation.Infinite
   function restartIfNeeded(){stop();marqueeText.x=0;if(marqueeRoot.visible&&marqueeRoot.overflowing)start()}
   PauseAnimation{duration:1400}
   NumberAnimation{target:marqueeText;property:"x";to:marqueeRoot.width-marqueeText.implicitWidth;duration:Math.max(1800,(marqueeText.implicitWidth-marqueeRoot.width)*22);easing.type:Easing.InOutSine}
   PauseAnimation{duration:1100}
   NumberAnimation{target:marqueeText;property:"x";to:0;duration:420;easing.type:Easing.OutCubic}
  }
 }
 component Icon:Image{property int size:18;property string customColor:"";width:size;height:size;Layout.preferredWidth:size;Layout.preferredHeight:size;Layout.minimumWidth:size;Layout.maximumWidth:size;Layout.minimumHeight:size;Layout.maximumHeight:size;sourceSize.width:size*3;sourceSize.height:size*3;fillMode:Image.PreserveAspectFit;smooth:true;mipmap:true;layer.enabled:true;layer.effect:MultiEffect{colorization:1;colorizationColor:customColor!==""?customColor:(musicbox.darkMode?"#FFFFFF":Mb.Theme.adaptiveColor("#46505E"))}}
 component BrandMark:Item{id:brandMark;property real phase:0;property bool animated:false;readonly property bool live:visible&&(animated||brandHover.containsMouse);width:44;height:44;transform:Translate{y:brandMark.live?-1.2*Math.abs(Math.sin(brandMark.phase*Math.PI*2)):0}NumberAnimation on phase{from:0;to:1;duration:1650;loops:Animation.Infinite;easing.type:Easing.Linear;running:brandMark.live}
  Rectangle{anchors.centerIn:parent;width:parent.width*1.25;height:width;radius:width/2;color:Mb.Theme.adaptiveColor("#5050E9FF");opacity:brandMark.animated?.35+.25*Math.abs(Math.sin(brandMark.phase*Math.PI*2)):0;scale:1+.06*Math.abs(Math.sin(brandMark.phase*Math.PI*2));layer.enabled:brandMark.animated;layer.effect:MultiEffect{blurEnabled:true;blur:1;blurMax:40}}
  Image{anchors.fill:parent;source:"../assets/logo_cube.png";fillMode:Image.PreserveAspectFit;smooth:true;mipmap:true;layer.enabled:Mb.Theme.orange;layer.effect:MultiEffect{colorization:1;colorizationColor:"#FF9F43"}}
  Canvas{id:brandWave;anchors.fill:parent;onPaint:{var c=getContext("2d");c.reset();var raw=[[18,238],[32,245],[43,238],[56,192],[67,190],[83,282],[94,295],[120,122],[130,128],[148,361],[158,364],[177,244],[187,242],[201,302],[220,312]];var s=Math.min(width/446,height/488);var ox=(width-446*s)/2;var oy=(height-488*s)/2;var pts=[];for(var i=0;i<raw.length;i++){var t=i/(raw.length-1);var motion=brandMark.live?Math.sin(brandMark.phase*Math.PI*2-raw[i][0]/446*Math.PI*4)*Math.sin(t*Math.PI):0;pts.push([ox+raw[i][0]*s,oy+(raw[i][1]+15*motion)*s])}c.beginPath();c.moveTo(pts[0][0],pts[0][1]);for(var j=1;j<pts.length-1;j++){var mx=(pts[j][0]+pts[j+1][0])/2;var my=(pts[j][1]+pts[j+1][1])/2;c.quadraticCurveTo(pts[j][0],pts[j][1],mx,my)}c.lineTo(pts[pts.length-1][0],pts[pts.length-1][1]);c.strokeStyle=Mb.Theme.cyan.toString();c.lineWidth=Math.max(1,9*s);c.lineCap="round";c.lineJoin="round";c.shadowColor=w.accent.toString();c.shadowBlur=8*s;c.stroke()}Connections{target:brandMark;function onPhaseChanged(){brandWave.requestPaint()}}Connections{target:musicbox;function onAccentColorChanged(){brandWave.requestPaint()}function onDarkModeChanged(){brandWave.requestPaint()}}}
  MouseArea{id:brandHover;anchors.fill:parent;hoverEnabled:true;acceptedButtons:Qt.NoButton;onContainsMouseChanged:brandWave.requestPaint()}
 }
 component IconButton:AbstractButton{id:iconControl;property url iconSource;property int iconSize:17;property string iconColor:"";property bool busy:false;implicitWidth:34;implicitHeight:34;hoverEnabled:true;contentItem:Item{Icon{anchors.centerIn:parent;source:iconControl.iconSource;visible:!iconControl.busy;size:iconControl.iconSize;customColor:iconControl.iconColor;opacity:iconControl.enabled?(iconControl.hovered?1:.82):.3;Behavior on opacity{NumberAnimation{duration:100}}}Mb.Spinner{anchors.centerIn:parent;size:iconControl.iconSize+4;running:iconControl.busy;visible:running;headColor:iconControl.iconColor!==""?iconControl.iconColor:Mb.Theme.cyan}}background:Rectangle{radius:10;color:iconControl.down?(musicbox.darkMode?Mb.Theme.adaptiveColor("#303137"):Mb.Theme.adaptiveColor("#DCE2EA")):(iconControl.hovered?(musicbox.darkMode?Mb.Theme.adaptiveColor("#23242A"):Mb.Theme.adaptiveColor("#EBEFF5")):"transparent");border.width:iconControl.visualFocus?1:0;border.color:w.accent;Behavior on color{ColorAnimation{duration:110}}}scale:down?.92:1;Behavior on scale{NumberAnimation{duration:90;easing.type:Easing.OutCubic}}}
 component ActionItem:MenuItem{id:actionItem;property url iconSource:"";property bool critical:false;icon.source:iconSource;icon.color:critical?"#FF453A":(highlighted?w.accent:w.muted);Material.foreground:critical?"#FF453A":w.fg;leftPadding:14;rightPadding:18;implicitHeight:46;hoverEnabled:true;background:Rectangle{radius:9;color:actionItem.highlighted?(critical?(musicbox.darkMode?"#3A2022":"#FFE9E7"):(musicbox.darkMode?Mb.Theme.adaptiveColor("#292C33"):Mb.Theme.adaptiveColor("#E8F2FF"))):"transparent";Behavior on color{ColorAnimation{duration:100}}}}
 component CenterField:Mb.Field{implicitHeight:48}
 component Shimmer:Item{id:shimmer;property real cornerRadius:10;clip:true;Rectangle{anchors.fill:parent;radius:shimmer.cornerRadius;color:musicbox.darkMode?Mb.Theme.adaptiveColor("#24262B"):Mb.Theme.adaptiveColor("#E2E5EA")}Rectangle{id:wave;width:Math.max(70,parent.width*.55);height:parent.height;x:-width;gradient:Gradient{orientation:Gradient.Horizontal;GradientStop{position:0;color:"#00FFFFFF"}GradientStop{position:.5;color:musicbox.darkMode?Mb.Theme.adaptiveColor("#553A3D44"):"#AAF7F8FA"}GradientStop{position:1;color:"#00FFFFFF"}}NumberAnimation on x{from:-wave.width;to:shimmer.width;duration:1150;loops:Animation.Infinite;running:shimmer.visible}}}
 component SkeletonRow:Rectangle{width:ListView.view?ListView.view.width-20:500;height:74;radius:16;color:w.card;Shimmer{anchors.left:parent.left;anchors.leftMargin:10;anchors.verticalCenter:parent.verticalCenter;width:52;height:52;cornerRadius:12}Shimmer{anchors.left:parent.left;anchors.leftMargin:74;anchors.top:parent.top;anchors.topMargin:16;width:Math.max(120,parent.width*.55);height:15;cornerRadius:7}Shimmer{anchors.left:parent.left;anchors.leftMargin:74;anchors.top:parent.top;anchors.topMargin:43;width:Math.max(90,parent.width*.34);height:11;cornerRadius:6}}
 component CenterButton:Button{property color highlightedTextColor:Mb.Theme.accentText;implicitHeight:44;topPadding:0;bottomPadding:0;topInset:0;bottomInset:0;leftInset:0;rightInset:0;hoverEnabled:true;contentItem:Text{text:parent.text;color:parent.enabled?(parent.highlighted?parent.highlightedTextColor:w.fg):w.muted;font:parent.font;horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter}}
 component CenterCombo:ComboBox{implicitHeight:44;topPadding:0;bottomPadding:0;contentItem:Text{leftPadding:12;rightPadding:28;text:parent.displayText;color:parent.enabled?w.fg:w.muted;font:parent.font;verticalAlignment:Text.AlignVCenter;elide:Text.ElideRight}}
 component SolidBar:ScrollBar{policy:ScrollBar.AlwaysOn;implicitWidth:12;padding:2;minimumSize:.08;contentItem:Rectangle{implicitWidth:8;radius:4;color:parent.pressed?w.accent:(parent.hovered?(musicbox.darkMode?Mb.Theme.adaptiveColor("#74747C"):Mb.Theme.adaptiveColor("#77777F")):(musicbox.darkMode?Mb.Theme.adaptiveColor("#4A4A50"):Mb.Theme.adaptiveColor("#AEAEB4")));Behavior on color{ColorAnimation{duration:120}}}background:Rectangle{implicitWidth:12;radius:6;color:musicbox.darkMode?Mb.Theme.adaptiveColor("#17171A"):Mb.Theme.adaptiveColor("#E5E5EA")}}
 component Chip:Button{property string value;height:36;readonly property bool selected:w.libraryFilter===value;hoverEnabled:true;font.pixelSize:12;font.bold:selected;contentItem:Text{text:parent.text;color:parent.selected?Mb.Theme.accentText:(parent.hovered?w.fg:w.muted);font:parent.font;horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter}background:Rectangle{radius:18;color:parent.selected?w.accent:(parent.hovered?Mb.Theme.cardHover:w.card);border.width:parent.selected?0:1;border.color:w.line;Behavior on color{ColorAnimation{duration:120}}}onClicked:{w.synchronizingLibrarySearch=true;librarySearch.clear();w.synchronizingLibrarySearch=false;w.libraryFilter=value;w.libraryPlaylist="";w.libraryFolder="";musicbox.setLibraryFilter(value)}}
 component AutoDownloadPill:Rectangle{id:pillRoot;property string section:"";property bool isEnabled:false;property bool compact:false;visible:section!=="";implicitHeight:36;implicitWidth:pillRow.implicitWidth+(compact?18:24);radius:18;color:isEnabled?(Mb.Theme.accentSoft):(pillHover.containsMouse?Mb.Theme.cardHover:w.card);border.width:1;border.color:isEnabled?w.accent:w.line;scale:pillHover.pressed?.96:1;Behavior on color{ColorAnimation{duration:140}}Behavior on border.color{ColorAnimation{duration:140}}Behavior on scale{NumberAnimation{duration:80;easing.type:Easing.OutCubic}}ToolTip.visible:pillHover.containsMouse;ToolTip.delay:350;ToolTip.text:isEnabled?qsTr("Auto-descarga activada: las nuevas canciones se descargarán al agregarse"):qsTr("Activar auto-descarga para esta sección")
  property var status: ({})
  property real completionScale:1
  function updateProgress(){
   const next=musicbox.autoDownloadStatus(section)
   if(status.phase==="running"&&next.phase==="complete"){successFlash.restart();successBounce.restart()}
   status=next
  }
  transform:Scale{origin.x:pillRoot.width/2;origin.y:pillRoot.height/2;xScale:pillRoot.completionScale;yScale:pillRoot.completionScale}
  Timer{id:successFlash;interval:950}
  SequentialAnimation{id:successBounce
   NumberAnimation{target:pillRoot;property:"completionScale";to:1.07;duration:125;easing.type:Easing.OutCubic}
   NumberAnimation{target:pillRoot;property:"completionScale";to:1;duration:260;easing.type:Easing.OutBack}
  }
  Rectangle{anchors.fill:parent;radius:pillRoot.radius;color:"#238354";opacity:successFlash.running?.34:0;Behavior on opacity{NumberAnimation{duration:200}}}
  Rectangle{anchors{left:parent.left;right:parent.right;bottom:parent.bottom;leftMargin:12;rightMargin:12;bottomMargin:4}height:2;radius:1;visible:pillRoot.status.phase==="running";color:w.line
   Rectangle{height:parent.height;width:parent.width*(pillRoot.status.progress||0);radius:1;color:w.accent;Behavior on width{NumberAnimation{duration:220;easing.type:Easing.OutCubic}}}}
  Connections{target:musicbox;function onDownloadItemProgressChanged(){pillRoot.updateProgress()}}
  RowLayout{id:pillRow;anchors.centerIn:parent;spacing:pillRoot.compact?6:8;Icon{source:"icons/download.svg";size:14;customColor:pillRoot.isEnabled?w.accent:(musicbox.darkMode?Mb.Theme.adaptiveColor("#8E95A3"):Mb.Theme.adaptiveColor("#6D7685"))}Label{visible:!pillRoot.compact;text:pillRoot.status.phase==="running"?qsTr("Auto-descarga")+"  "+pillRoot.status.done+"/"+pillRoot.status.total:qsTr("Auto-descarga");font.pixelSize:12;font.bold:pillRoot.isEnabled;color:pillRoot.isEnabled?w.fg:w.muted}Rectangle{id:pillTrack;implicitWidth:30;implicitHeight:17;radius:9;color:pillRoot.isEnabled?w.accent:(musicbox.darkMode?Mb.Theme.adaptiveColor("#363943"):Mb.Theme.adaptiveColor("#C4CBD6"));Behavior on color{ColorAnimation{duration:140}}Rectangle{width:13;height:13;radius:7;y:2;x:pillRoot.isEnabled?(pillTrack.width-width-2):2;color:"#FFFFFF";Behavior on x{NumberAnimation{duration:160;easing.type:Easing.OutCubic}}}}}
  MouseArea{id:pillHover;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:{if(pillRoot.isEnabled){confirmAutoDlDialog.sectionToDisable=pillRoot.section;confirmAutoDlDialog.open()}else{musicbox.setAutoDownload(pillRoot.section,true)}}}
  function sync(){if(section)isEnabled=musicbox.isAutoDownload(section);updateProgress()}
  onSectionChanged:sync()
  Component.onCompleted:sync()
  Connections{target:musicbox;function onAutoDownloadChanged(){pillRoot.sync()}}
 }
 component Empty:ColumnLayout{property string emptyTitle;property string detailText;anchors.centerIn:parent;Label{Layout.alignment:Qt.AlignHCenter;text:parent.emptyTitle;color:w.fg;font.pixelSize:18;font.bold:true}Label{Layout.alignment:Qt.AlignHCenter;text:parent.detailText;color:w.muted}}
 component PlayerButton:IconButton{iconColor:w.fg}
 component ModeChip:AbstractButton{
  id:chip
  property bool active:false
  property bool shown:true
  property string label:""
  implicitHeight:34
  implicitWidth:shown?Math.max(62,chipText.implicitWidth+34):0
  opacity:shown?1:0
  scale:shown?(down?.95:1):.85
  visible:implicitWidth>1||opacity>0.01
  clip:true
  hoverEnabled:true
  Accessible.name:label
  Behavior on implicitWidth{NumberAnimation{duration:260;easing.type:Easing.OutCubic}}
  Behavior on opacity{NumberAnimation{duration:220;easing.type:Easing.OutCubic}}
  Behavior on scale{NumberAnimation{duration:220;easing.type:Easing.OutBack}}
  contentItem:Text{id:chipText;text:chip.label;color:chip.active?w.panel:(musicbox.darkMode?"#F5F7FA":"#181C24");font.pixelSize:13;font.weight:chip.active?Font.Bold:Font.DemiBold;horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter;Behavior on color{ColorAnimation{duration:160}}}
  background:Rectangle{radius:17;color:chip.active?w.fg:(chip.hovered?(musicbox.darkMode?"#33FFFFFF":"#1F000000"):(musicbox.darkMode?"#14FFFFFF":"#0D000000"));border.width:chip.active?0:1;border.color:chip.hovered?(musicbox.darkMode?"#4DFFFFFF":"#29000000"):"transparent";Behavior on color{ColorAnimation{duration:160}}Behavior on border.color{ColorAnimation{duration:160}}}
 }
 component PlayerSlider:Slider{
  id:control
  property bool waveBar:false
  property bool fillGradient:false
  // Con el crossfade activo la barra muestra el relieve de volumen y la mezcla (como en Android y la web).
  readonly property bool waveOn:waveBar&&musicbox.crossfadeSeconds>0&&musicbox.crossfadeBar
  // Como la barra de la web: línea fina que engorda al pasar el cursor, con el tirador solo entonces.
  readonly property bool lively:waveBar&&(control.hovered||control.pressed)
  implicitHeight:waveOn?36:18
  hoverEnabled:true
  Behavior on implicitHeight{NumberAnimation{duration:320;easing.type:Easing.OutCubic}}
  enabled:!(waveBar&&musicbox.mixing)
  background:Item{x:control.leftPadding;y:0;width:control.availableWidth;height:control.height
   Rectangle{id:trackLine;anchors.verticalCenter:parent.verticalCenter;width:parent.width;height:control.waveBar?(control.lively?6:4):4;radius:height/2;color:musicbox.darkMode?"#40FFFFFF":"#40000000";opacity:control.waveOn?0:1
    Behavior on opacity{NumberAnimation{duration:300}}
    Behavior on height{NumberAnimation{duration:110}}
    Rectangle{width:control.visualPosition*parent.width;height:parent.height;radius:height/2;color:w.fg;visible:!control.fillGradient}
    Rectangle{width:control.visualPosition*parent.width;height:parent.height;radius:height/2;visible:control.fillGradient;gradient:Gradient{orientation:Gradient.Horizontal;GradientStop{position:0;color:w.accent}GradientStop{position:1;color:Mb.Theme.cyan}}}}
   Mb.WaveBar{objectName:"waveBar";anchors.fill:parent;visible:control.waveBar;active:control.waveOn;wave:musicbox.currentWave;nextWave:musicbox.nextWave;position:musicbox.playerPosition;duration:musicbox.playerDuration;zoneMs:musicbox.crossfadeZoneMs;endMs:musicbox.crossfadeEndMs;mixing:musicbox.mixing;playing:musicbox.playing;seed:String(musicbox.currentTrack.id||musicbox.currentTrack.path||"");ink:w.fg;accent:w.accent}
  }
  handle:Rectangle{x:control.leftPadding+control.visualPosition*(control.availableWidth-width);y:control.topPadding+control.availableHeight/2-height/2;width:control.pressed?16:13;height:width;radius:width/2;color:w.fg;opacity:control.waveOn?0:(control.waveBar?(control.lively?1:0):1);Behavior on opacity{NumberAnimation{duration:160}}}
 }
 component Nav:Button{id:navRoot;property int target;property url iconSource;property string label;implicitHeight:44;implicitWidth:44;Layout.preferredHeight:44;Layout.preferredWidth:musicbox.sidebarExpanded?-1:44;Layout.fillWidth:musicbox.sidebarExpanded;Layout.alignment:Qt.AlignHCenter;leftPadding:0;rightPadding:0;topInset:0;bottomInset:0;leftInset:0;rightInset:0;checkable:true;hoverEnabled:true;checked:w.page===target;font.bold:checked;ToolTip.visible:hovered&&!musicbox.sidebarExpanded;ToolTip.text:label;contentItem:Item{Icon{anchors.verticalCenter:parent.verticalCenter;x:musicbox.sidebarExpanded?12:Math.round((parent.width-width)/2);source:navRoot.iconSource;size:20;opacity:navRoot.checked?1:(navRoot.hovered?.9:.68);Behavior on x{NumberAnimation{duration:210;easing.type:Easing.OutCubic}}Behavior on opacity{NumberAnimation{duration:110}}}Text{visible:musicbox.sidebarExpanded;anchors.left:parent.left;anchors.leftMargin:44;anchors.right:parent.right;anchors.verticalCenter:parent.verticalCenter;text:navRoot.label;color:navRoot.checked?w.fg:(navRoot.hovered?w.fg:w.muted);font:navRoot.font;verticalAlignment:Text.AlignVCenter;opacity:visible?1:0;Behavior on opacity{NumberAnimation{duration:120}}Behavior on color{ColorAnimation{duration:120}}}}background:Rectangle{radius:12;color:navRoot.checked?(Mb.Theme.accentSoft):(navRoot.hovered?(musicbox.darkMode?Mb.Theme.adaptiveColor("#24262D"):Mb.Theme.adaptiveColor("#EEF2F7")):"transparent");Behavior on color{ColorAnimation{duration:120}}}onClicked:w.page=target}
 component RoundedArtwork:Rectangle {
  id:artFrame;radius:10;clip:true
  layer.enabled:true
  // La máscara debe ser un hijo real de la escena: un Rectangle en línea nunca se renderiza y dejaba la portada vacía.
  Rectangle{id:artMask;anchors.fill:parent;radius:artFrame.radius;layer.enabled:true;visible:false}
  layer.effect:MultiEffect{maskEnabled:true;maskSource:artMask;maskThresholdMin:.5;maskSpreadAtMin:1}
 }
 component AccountAvatar:RoundedArtwork {
  property color initialColor: "white"
  property int initialSize: 14
  readonly property bool photoReady: profilePicture.status === Image.Ready
  radius: width / 2
  color: w.accent
  Image {
   id: profilePicture
   anchors.fill: parent
   source: musicbox.user.photo || ""
   sourceSize.width: 128
   sourceSize.height: 128
   fillMode: Image.PreserveAspectCrop
   asynchronous: true
   visible: parent.photoReady
  }
  Text {
   anchors.centerIn: parent
   visible: !parent.photoReady
   text: (musicbox.user.name || musicbox.user.email || "U").charAt(0).toUpperCase()
   color: parent.initialColor
   font.bold: true
   font.pixelSize: parent.initialSize
  }
 }
 component RowItem:Rectangle{id:rowRoot;property var itemData:({});property bool web:false;property bool libraryRow:false;property var onlineList:[];property int onlineIndex:-1;property int queuePosition:-1;property string mixKey:"";property int mixIndex:-1;readonly property string itemKind:itemData.kind||"";readonly property bool navigable:itemKind==="artist"||itemKind==="album"||itemKind==="playlist";property bool active:!navigable&&((!!itemData.path&&itemData.path===(musicbox.currentTrack.path||""))||(!!itemData.id&&itemData.id===(musicbox.currentTrack.id||""))||(!!itemData.url&&itemData.url===(musicbox.currentTrack.url||"")));property bool isDownloading:!navigable&&(musicbox.downloadingIds.indexOf(itemData.id)!==-1||(itemData.downloading||false));width:ListView.view?ListView.view.width-20:500;height:64;radius:12;color:active?(musicbox.darkMode?Mb.Theme.adaptiveColor("#172B43"):Mb.Theme.adaptiveColor("#DDEEFF")):(mouse.containsMouse?(musicbox.darkMode?Mb.Theme.adaptiveColor("#25282E"):Mb.Theme.adaptiveColor("#E7EDF5")):w.card);scale:mouse.pressed?.995:1;Behavior on color{ColorAnimation{duration:120}}Behavior on scale{NumberAnimation{duration:90}}
  RowLayout{anchors.fill:parent;anchors.margins:7;anchors.rightMargin:navigable?48:84;spacing:9;RoundedArtwork{Layout.preferredWidth:itemKind==="video"&&web?84:52;Layout.preferredHeight:52;radius:itemKind==="artist"?26:10;color:Mb.Theme.adaptiveColor("#283140");clip:true;Image{id:rowCover;anchors.fill:parent;source:itemData.thumbnail||itemData.photo||"";fillMode:Image.PreserveAspectCrop;asynchronous:true}Shimmer{anchors.fill:parent;cornerRadius:itemKind==="artist"?26:12;visible:rowCover.status===Image.Loading}Icon{anchors.centerIn:parent;visible:!(itemData.thumbnail||itemData.photo);source:itemKind==="playlist"?"icons/playlist.svg":"icons/music.svg";size:22}Rectangle{anchors.centerIn:parent;width:34;height:34;radius:10;color:Mb.Theme.adaptiveColor("#D9101822");visible:rowRoot.active&&musicbox.playerLoading&&!rowRoot.isDownloading;Mb.Spinner{anchors.centerIn:parent;size:24;running:parent.visible}}}ColumnLayout{Layout.fillWidth:true;Label{Layout.fillWidth:true;text:itemData.title||itemData.name||"";color:active?w.accent:w.fg;font.bold:true;elide:Text.ElideRight}RowLayout{Layout.fillWidth:true;spacing:6;Rectangle{objectName:"rowDownloadRing";visible:rowRoot.isDownloading&&musicbox.activeDownloadId===itemData.id;Layout.preferredWidth:24;Layout.preferredHeight:24;radius:7;color:Mb.Theme.adaptiveColor("#99101822");Mb.Spinner{anchors.centerIn:parent;size:17;thickness:2.5;running:parent.visible;accentColor:w.accent;headColor:w.fg;progress:(itemData.id in musicbox.downloadItemProgress)?musicbox.downloadItemProgress[itemData.id]:-1}}Mb.DownloadBadge{id:rowDlBadge;objectName:"rowDownloadBadge";visible:!rowRoot.navigable&&(itemData.downloaded||false)&&!rowRoot.isDownloading;fromFolder:itemData.fromFolder||false;Layout.preferredWidth:24;Layout.preferredHeight:24}Label{objectName:"rowSubtitle";Layout.fillWidth:true;text:itemData.subtitle||"";color:w.muted;font.pixelSize:12;elide:Text.ElideRight}}}Label{objectName:"rowPlays";visible:!rowRoot.navigable&&(itemData.clicks||0)>0;text:"🎧 "+itemData.clicks;color:w.muted;font.pixelSize:11;Layout.rightMargin:4}Label{objectName:"rowDuration";visible:!rowRoot.navigable&&(itemData.duration||0)>0;text:w.clock((itemData.duration||0)*1000);color:w.muted;font.pixelSize:11;Layout.rightMargin:4}}
  MouseArea{id:mouse;anchors.fill:parent;anchors.rightMargin:navigable?0:84;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:{if(itemKind==="artist"){musicbox.openArtist(itemData.browseId||itemData.browse_id||"",itemData.name||itemData.title||"");return}if(itemKind==="album"){musicbox.openAlbum(itemData.browseId||itemData.browse_id||"");return}if(itemKind==="playlist"){musicbox.openOnlinePlaylist(itemData.browseId||itemData.browse_id||"",itemData.title||"",itemData.subtitle||"",itemData.thumbnail||"");return}if(mixKey!==""&&mixIndex>=0){musicbox.playHomeMixFrom(mixKey,mixIndex,false);return}queuePosition>=0?musicbox.playQueueIndex(queuePosition):(onlineIndex>=0?musicbox.playOnlineList(onlineList,onlineIndex):(libraryRow?musicbox.playLibraryTrack(itemData):(web||itemData.web?musicbox.playOnline(itemData):musicbox.playTrack(itemData))))}}
  Icon{visible:navigable;anchors.right:parent.right;anchors.rightMargin:14;anchors.verticalCenter:parent.verticalCenter;source:"icons/forward.svg";size:16;opacity:mouse.containsMouse?.95:.55}
  Row{visible:!navigable;anchors.right:parent.right;anchors.rightMargin:8;anchors.verticalCenter:parent.verticalCenter;spacing:4;z:3
   IconButton{iconSource:(itemData.favorite||false)?"icons/heart_filled.svg":"icons/heart.svg";iconColor:(itemData.favorite||false)?"#FF375F":"";iconSize:18;opacity:(itemData.favorite||false)?1.0:(hovered?1.0:(mouse.containsMouse?.85:.55));ToolTip.visible:hovered;ToolTip.text:(itemData.favorite||false)?qsTr("Quitar de favoritas"):qsTr("Agregar a favoritas");onClicked:musicbox.toggleFavoriteFor(itemData)}
   IconButton{id:moreBtn;objectName:"trackMoreButton";iconSource:"icons/more.svg";iconSize:18;ToolTip.visible:hovered;ToolTip.text:qsTr("Más opciones");onClicked:rowMenu.popup(moreBtn,moreBtn.width-rowMenu.implicitWidth,moreBtn.height+4)}
  }
  Menu{id:rowMenu;margins:12;background:Rectangle{implicitWidth:278;radius:14;color:w.panel;border.width:1;border.color:w.line}ActionItem{visible:(web||(itemData.web||false))&&!(itemData.downloaded||false)&&!rowRoot.isDownloading;height:visible?implicitHeight:0;text:qsTr("Descargar canción");iconSource:"icons/download.svg";onTriggered:musicbox.downloadOnlineTrack(itemData)}ActionItem{text:active&&musicbox.playing?qsTr("Pausar"):qsTr("Reproducir");iconSource:active&&musicbox.playing?"icons/pause.svg":"icons/play.svg";onTriggered:active?musicbox.togglePlayback():((web||(itemData.web||false))?musicbox.playOnline(itemData):musicbox.playTrack(itemData))}ActionItem{text:qsTr("Reproducir a continuación");iconSource:"icons/next.svg";onTriggered:musicbox.playNextTrack(itemData)}ActionItem{text:qsTr("Agregar a la cola");iconSource:"icons/queue.svg";onTriggered:musicbox.addToQueue(itemData)}MenuSeparator{}ActionItem{text:itemData.favorite?qsTr("Quitar de favoritas"):qsTr("Agregar a favoritas");iconSource:itemData.favorite?"icons/heart_filled.svg":"icons/heart.svg";onTriggered:musicbox.toggleFavoriteFor(itemData)}ActionItem{text:qsTr("Agregar a playlist");iconSource:"icons/playlist.svg";onTriggered:{addToPlaylistDialog.openFor(itemData)}}ActionItem{objectName:"moveTrackAction";visible:libraryRow&&w.libraryPlaylist!==""&&!!itemData.playlistKey;height:visible?implicitHeight:0;text:qsTr("Mover a otra playlist");iconSource:"icons/forward.svg";onTriggered:addToPlaylistDialog.openFor(itemData,w.libraryPlaylist)}MenuSeparator{}ActionItem{text:qsTr("Canciones similares");iconSource:"icons/music.svg";onTriggered:relatedDialog.openFor(itemData)}ActionItem{text:qsTr("Ver alternativas");iconSource:"icons/sparkle.svg";onTriggered:alternativesDialog.openFor(itemData)}ActionItem{text:qsTr("Información de la canción");iconSource:"icons/info.svg";onTriggered:trackInfoDialog.openFor(itemData)}ActionItem{visible:!!itemData.path;height:visible?implicitHeight:0;text:qsTr("Mostrar en carpeta");iconSource:"icons/folder.svg";onTriggered:musicbox.showInFolder(itemData.path)}MenuSeparator{visible:(w.libraryPlaylist!==""&&!!itemData.playlistKey)||!!itemData.path;height:visible?implicitHeight:0}ActionItem{visible:w.libraryPlaylist!==""&&!!itemData.playlistKey;height:visible?implicitHeight:0;text:qsTr("Quitar de esta playlist");iconSource:"icons/close.svg";critical:true;onTriggered:musicbox.removeTrackFromPlaylist(w.libraryPlaylist,itemData.playlistKey)}ActionItem{visible:!!itemData.path;height:visible?implicitHeight:0;text:qsTr("Eliminar del dispositivo");iconSource:"icons/trash.svg";critical:true;onTriggered:{deleteTrackDialog.targetTrack=itemData;deleteTrackDialog.open()}}} }
 component ForYouCard:Rectangle{id:fyRoot;objectName:"forYouCard";property var itemData:({});readonly property bool active:!!itemData.id&&(musicbox.currentTrack.id||"")===itemData.id;readonly property bool isDownloading:musicbox.downloadingIds.indexOf(itemData.id)!==-1;Layout.fillWidth:true;Layout.preferredWidth:172;Layout.maximumWidth:216;implicitWidth:172;implicitHeight:fyBox.height+96;height:fyBox.height+96;radius:16;color:active?(musicbox.darkMode?Mb.Theme.adaptiveColor("#172B43"):Mb.Theme.adaptiveColor("#DDEEFF")):(fyMouse.containsMouse?(musicbox.darkMode?Mb.Theme.adaptiveColor("#25282E"):Mb.Theme.adaptiveColor("#E7EDF5")):w.card);border.width:active?1:0;border.color:w.accent;scale:fyMouse.pressed?.985:1;Behavior on color{ColorAnimation{duration:120}}Behavior on scale{NumberAnimation{duration:90}}
  Item{id:fyBox;x:8;y:8;width:Math.max(120,parent.width-16);height:width
   Image{id:fyCover;anchors.fill:parent;source:itemData.thumbnail||"";fillMode:Image.PreserveAspectCrop;asynchronous:true;visible:false}
   Rectangle{id:fyMask;anchors.fill:parent;radius:12;layer.enabled:true;visible:false}
   MultiEffect{anchors.fill:parent;source:fyCover;maskEnabled:true;maskSource:fyMask;visible:fyCover.status===Image.Ready}
   Shimmer{anchors.fill:parent;cornerRadius:12;visible:fyCover.status!==Image.Ready}
   Rectangle{anchors.fill:parent;radius:12;color:"#80000000";opacity:fyMouse.containsMouse||fyRoot.active?1:0;Behavior on opacity{NumberAnimation{duration:130}}Icon{anchors.centerIn:parent;source:fyRoot.active&&musicbox.playing?"icons/pause.svg":"icons/play.svg";customColor:"#FFFFFF";size:30}}
   Rectangle{anchors.centerIn:parent;width:40;height:40;radius:12;color:Mb.Theme.adaptiveColor("#D9101822");visible:fyRoot.active&&musicbox.playerLoading&&!fyRoot.isDownloading;Mb.Spinner{anchors.centerIn:parent;size:30;running:parent.visible}}}

  Column{objectName:"forYouText";x:12;y:fyBox.height+14;width:Math.max(96,parent.width-24);spacing:2;Label{width:parent.width;text:itemData.title||"";color:fyRoot.active?w.accent:w.fg;font.bold:true;font.pixelSize:12;elide:Text.ElideRight}RowLayout{width:parent.width;spacing:4
    Mb.Spinner{Layout.preferredWidth:18;Layout.preferredHeight:18;visible:fyRoot.isDownloading;size:18;running:visible;progress:fyRoot.isDownloading&&(itemData.id in musicbox.downloadItemProgress)?musicbox.downloadItemProgress[itemData.id]:-1}
    Mb.DownloadBadge{visible:(itemData.downloaded||false)&&!fyRoot.isDownloading;fromFolder:itemData.fromFolder||false;Layout.preferredWidth:20;Layout.preferredHeight:20}
    Label{Layout.fillWidth:true;text:itemData.subtitle||"";color:w.muted;font.pixelSize:11;elide:Text.ElideRight}}}
  MouseArea{id:fyMouse;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:fyRoot.active?musicbox.togglePlayback():musicbox.playOnline(itemData)}
  Row{anchors.right:parent.right;anchors.bottom:parent.bottom;anchors.rightMargin:6;anchors.bottomMargin:6;spacing:6;z:3;objectName:"forYouActions"
   IconButton{iconSource:(itemData.favorite||false)?"icons/heart_filled.svg":"icons/heart.svg";iconColor:(itemData.favorite||false)?"#FF375F":"";iconSize:16;implicitWidth:30;implicitHeight:30;opacity:(itemData.favorite||false)||hovered||fyMouse.containsMouse?1:.6;ToolTip.visible:hovered;ToolTip.text:(itemData.favorite||false)?qsTr("Quitar de favoritas"):qsTr("Agregar a favoritas");onClicked:musicbox.toggleFavoriteFor(itemData)}
   IconButton{id:fyMore;iconSource:"icons/more.svg";iconSize:16;implicitWidth:30;implicitHeight:30;ToolTip.visible:hovered;ToolTip.text:qsTr("Más opciones");onClicked:fyMenu.popup(fyMore,fyMore.width-fyMenu.implicitWidth,fyMore.height+4)}}
  Menu{id:fyMenu;background:Rectangle{implicitWidth:250;radius:14;color:w.panel;border.width:1;border.color:w.line}
   ActionItem{text:qsTr("Reproducir a continuación");iconSource:"icons/next.svg";onTriggered:musicbox.playNextTrack(itemData)}
   ActionItem{text:qsTr("Agregar a la cola");iconSource:"icons/queue.svg";onTriggered:musicbox.addToQueue(itemData)}
   ActionItem{text:qsTr("Agregar a playlist");iconSource:"icons/playlist.svg";onTriggered:{addToPlaylistDialog.openFor(itemData)}}
   ActionItem{visible:!(itemData.downloaded||false)&&!fyRoot.isDownloading;height:visible?implicitHeight:0;text:qsTr("Descargar canción");iconSource:"icons/download.svg";onTriggered:musicbox.downloadOnlineTrack(itemData)}
   MenuSeparator{}
   ActionItem{text:qsTr("Canciones similares");iconSource:"icons/music.svg";onTriggered:relatedDialog.openFor(itemData)}ActionItem{text:qsTr("Ver alternativas");iconSource:"icons/sparkle.svg";onTriggered:alternativesDialog.openFor(itemData)}
   ActionItem{text:qsTr("Información de la canción");iconSource:"icons/info.svg";onTriggered:trackInfoDialog.openFor(itemData)}
  }
 }
 component RecentCard:Rectangle{id:rcRoot;objectName:"recentCard";property var itemData:({});readonly property bool active:(!!itemData.path&&itemData.path===(musicbox.currentTrack.path||""))||(!!itemData.id&&itemData.id===(musicbox.currentTrack.id||""));Layout.fillWidth:true;Layout.preferredWidth:172;Layout.maximumWidth:216;implicitWidth:172;implicitHeight:rcBox.height+96;height:rcBox.height+96;radius:16;color:active?(musicbox.darkMode?Mb.Theme.adaptiveColor("#172B43"):Mb.Theme.adaptiveColor("#DDEEFF")):(rcMouse.containsMouse?(musicbox.darkMode?Mb.Theme.adaptiveColor("#25282E"):Mb.Theme.adaptiveColor("#E7EDF5")):w.card);border.width:active?1:0;border.color:w.accent;scale:rcMouse.pressed?.985:1;Behavior on color{ColorAnimation{duration:120}}Behavior on scale{NumberAnimation{duration:90}}
  Item{id:rcBox;x:8;y:8;width:Math.max(120,parent.width-16);height:width
   RoundedArtwork{anchors.fill:parent;radius:12;color:Mb.Theme.adaptiveColor("#283140");clip:true
    Image{id:rcCover;anchors.fill:parent;source:itemData.thumbnail||"";fillMode:Image.PreserveAspectCrop;asynchronous:true}
    Shimmer{anchors.fill:parent;cornerRadius:12;visible:rcCover.status===Image.Loading}
    Icon{anchors.centerIn:parent;visible:!itemData.thumbnail||rcCover.status===Image.Error;source:"icons/music.svg";size:30}}
   Rectangle{anchors.right:parent.right;anchors.bottom:parent.bottom;anchors.margins:8;width:36;height:36;radius:18;color:w.accent;opacity:rcMouse.containsMouse||rcRoot.active?1:0;Behavior on opacity{NumberAnimation{duration:150}}Icon{anchors.centerIn:parent;source:rcRoot.active&&musicbox.playing?"icons/pause.svg":"icons/play.svg";customColor:"#FFFFFF";size:17}}}
  Column{x:12;y:rcBox.height+14;width:Math.max(96,parent.width-24);spacing:2
   Label{width:parent.width;text:itemData.title||"";color:rcRoot.active?w.accent:w.fg;font.bold:true;font.pixelSize:12;elide:Text.ElideRight}
   Label{width:parent.width;text:itemData.artist||itemData.subtitle||"";color:w.muted;font.pixelSize:11;elide:Text.ElideRight}}
  MouseArea{id:rcMouse;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:rcRoot.active?musicbox.togglePlayback():(itemData.path?musicbox.playTrack(itemData):musicbox.playOnline(itemData))}
  Row{anchors.right:parent.right;anchors.bottom:parent.bottom;anchors.rightMargin:6;anchors.bottomMargin:6;spacing:6;z:3
   IconButton{iconSource:(itemData.favorite||false)?"icons/heart_filled.svg":"icons/heart.svg";iconColor:(itemData.favorite||false)?"#FF375F":"";iconSize:16;implicitWidth:30;implicitHeight:30;opacity:(itemData.favorite||false)||hovered||rcMouse.containsMouse?1:.6;ToolTip.visible:hovered;ToolTip.text:(itemData.favorite||false)?qsTr("Quitar de favoritas"):qsTr("Agregar a favoritas");onClicked:musicbox.toggleFavoriteFor(itemData)}
   IconButton{id:rcMore;iconSource:"icons/more.svg";iconSize:16;implicitWidth:30;implicitHeight:30;ToolTip.visible:hovered;ToolTip.text:qsTr("Más opciones");onClicked:rcMenu.popup(rcMore,rcMore.width-rcMenu.implicitWidth,rcMore.height+4)}}
  Menu{id:rcMenu;background:Rectangle{implicitWidth:250;radius:14;color:w.panel;border.width:1;border.color:w.line}
   ActionItem{text:qsTr("Reproducir a continuación");iconSource:"icons/next.svg";onTriggered:musicbox.playNextTrack(itemData)}
   ActionItem{text:qsTr("Agregar a la cola");iconSource:"icons/queue.svg";onTriggered:musicbox.addToQueue(itemData)}
   ActionItem{text:qsTr("Agregar a playlist");iconSource:"icons/playlist.svg";onTriggered:{addToPlaylistDialog.openFor(itemData)}}
   MenuSeparator{}
   ActionItem{text:qsTr("Canciones similares");iconSource:"icons/music.svg";onTriggered:relatedDialog.openFor(itemData)}
   ActionItem{text:qsTr("Ver alternativas");iconSource:"icons/sparkle.svg";onTriggered:alternativesDialog.openFor(itemData)}
   ActionItem{text:qsTr("Información de la canción");iconSource:"icons/info.svg";onTriggered:trackInfoDialog.openFor(itemData)}
  }
 }
 component ArtistBubble:Item{id:abRoot;property var artist:({});width:112;height:150
  Item{id:abPhoto;x:8;y:4;width:96;height:96
   Rectangle{anchors.fill:parent;radius:width/2;color:w.card}
   Image{id:abImg;anchors.fill:parent;source:artist.photo||"";fillMode:Image.PreserveAspectCrop;asynchronous:true;visible:false}
   Rectangle{id:abMask;anchors.fill:parent;radius:width/2;layer.enabled:true;visible:false}
   MultiEffect{anchors.fill:parent;source:abImg;maskEnabled:true;maskSource:abMask;visible:abImg.status===Image.Ready}
   Label{anchors.centerIn:parent;visible:abImg.status!==Image.Ready;text:(artist.name||"?").charAt(0).toUpperCase();color:w.muted;font.pixelSize:34;font.bold:true}
   Rectangle{anchors.fill:parent;radius:width/2;color:"transparent";border.width:abMouse.containsMouse?3:2;border.color:abMouse.containsMouse?w.accent:(musicbox.darkMode?Mb.Theme.adaptiveColor("#3A3D46"):Mb.Theme.adaptiveColor("#C9D0DB"));Behavior on border.color{ColorAnimation{duration:130}}}
   scale:abMouse.pressed?.95:(abMouse.containsMouse?1.04:1);Behavior on scale{NumberAnimation{duration:110;easing.type:Easing.OutCubic}}}
  Label{x:0;y:106;width:parent.width;text:artist.name||"";color:w.fg;font.pixelSize:12;font.bold:true;horizontalAlignment:Text.AlignHCenter;wrapMode:Text.WordWrap;maximumLineCount:2;elide:Text.ElideRight}
  MouseArea{id:abMouse;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:musicbox.openArtist(artist.browseId||"",artist.name||"")}}
 component AlbumCard:Rectangle{id:alRoot;property var album:({});width:156;height:206;radius:16;color:alMouse.containsMouse?(musicbox.darkMode?Mb.Theme.adaptiveColor("#25282E"):Mb.Theme.adaptiveColor("#E7EDF5")):w.card;scale:alMouse.pressed?.985:1;Behavior on color{ColorAnimation{duration:120}}Behavior on scale{NumberAnimation{duration:90}}
  Item{x:8;y:8;width:140;height:140
   Image{id:alImg;anchors.fill:parent;source:album.thumbnail||"";fillMode:Image.PreserveAspectCrop;asynchronous:true;visible:false}
   Rectangle{id:alMask;anchors.fill:parent;radius:12;layer.enabled:true;visible:false}
   MultiEffect{anchors.fill:parent;source:alImg;maskEnabled:true;maskSource:alMask;visible:alImg.status===Image.Ready}
   Shimmer{anchors.fill:parent;cornerRadius:12;visible:alImg.status!==Image.Ready}}
  Column{x:12;y:154;width:132;spacing:2;Label{width:parent.width;text:album.title||"";color:w.fg;font.bold:true;font.pixelSize:12;elide:Text.ElideRight}Label{width:parent.width;text:(album.year||"")+(album.year&&album.kind==="single"?" · ":"")+(album.kind==="single"?qsTr("Sencillo"):"");color:w.muted;font.pixelSize:11;elide:Text.ElideRight}}
  MouseArea{id:alMouse;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:musicbox.openAlbum(album.browse_id||"")}}
 readonly property bool sideLayout: width >= 1200
 readonly property bool sidePlayerVisible: sideLayout && !expanded && (Object.keys(musicbox.currentTrack).length > 0 || musicbox.connectRemoteActive)
 readonly property bool sideDrawerOpen: sideLayout && !expanded && ((sideLyricsOpen && musicbox.lyrics.available) || sideQueueOpen)
 readonly property int sideDrawerWidth: sideDrawerOpen ? Math.round(Math.max(286, Math.min(360, width * 0.23))) : 0
 readonly property int sidePlayerMinWidth: 320
 readonly property int sidePlayerDefaultWidth: Math.round(Math.max(324, Math.min(372, width * 0.25)))
 readonly property int sidePlayerMaxWidth: Math.max(sidePlayerMinWidth, Math.min(560, Math.round(width * 0.48), Math.round(width - sidebar.width - sideDrawerWidth - 340)))
 readonly property int effectiveSidePlayerWidth: !sidePlayerVisible ? 0 : Math.round(Math.max(sidePlayerMinWidth, Math.min(sidePlayerMaxWidth, sidePlayerDragWidth > 0 ? sidePlayerDragWidth : (musicbox.sidePlayerWidth > 0 ? musicbox.sidePlayerWidth : sidePlayerDefaultWidth))))
 onSideLayoutChanged:{
  if(sideLayout){
   if(lyricsDrawer.opened){lyricsDrawer.close();sideLyricsOpen=true}
   if(queueDrawer.opened){queueDrawer.close();sideQueueOpen=true}
  }else{
   if(sideLyricsOpen){sideLyricsOpen=false;if(!expanded)lyricsDrawer.open()}
   if(sideQueueOpen){sideQueueOpen=false;if(!expanded)queueDrawer.open()}
  }
 }
 ColumnLayout{id:applicationContent;anchors.fill:parent;spacing:0
 RowLayout{Layout.fillWidth:true;Layout.fillHeight:true;spacing:0
  Rectangle{id:sidebar;z:10;Layout.preferredWidth:musicbox.sidebarExpanded?230:76;Layout.fillHeight:true;color:w.panel;Behavior on Layout.preferredWidth{NumberAnimation{duration:240;easing.type:Easing.OutCubic}}ColumnLayout{anchors.fill:parent;anchors.margins:musicbox.sidebarExpanded?16:14;spacing:8
   RowLayout{Layout.fillWidth:true;Layout.bottomMargin:18;Item{visible:!musicbox.sidebarExpanded;Layout.fillWidth:true}AbstractButton{objectName:"homeLogoButton";implicitWidth:44;implicitHeight:44;hoverEnabled:true;Accessible.name:qsTr("Inicio");ToolTip.visible:hovered;ToolTip.text:qsTr("Inicio");contentItem:BrandMark{}background:Item{}onClicked:w.page=0}ColumnLayout{visible:musicbox.sidebarExpanded;opacity:visible?1:0;Behavior on opacity{NumberAnimation{duration:140}}Label{text:"MusicBox";color:w.fg;font.pixelSize:20;font.bold:true}Label{text:qsTr("Escritorio");color:w.muted;font.pixelSize:11}}Item{visible:!musicbox.sidebarExpanded;Layout.fillWidth:true}}
   Nav{label:qsTr("Inicio");iconSource:"icons/search.svg";target:0}Nav{label:qsTr("Mi música");iconSource:"icons/music.svg";target:1}Nav{label:qsTr("Descargas");iconSource:"icons/download.svg";target:2}Nav{label:qsTr("Historial");iconSource:"icons/history.svg";target:3}
   Rectangle{Layout.fillWidth:true;Layout.topMargin:4;Layout.bottomMargin:2;Layout.preferredHeight:1;color:w.line;opacity:0.65}
   AbstractButton{id:sidebarNewPlBtn;objectName:"sidebarNewPlaylistButton";padding:0;Layout.fillWidth:musicbox.sidebarExpanded;Layout.preferredWidth:musicbox.sidebarExpanded?-1:44;Layout.preferredHeight:musicbox.sidebarExpanded?36:44;Layout.alignment:Qt.AlignHCenter;hoverEnabled:true;Accessible.name:qsTr("Nueva playlist");ToolTip.visible:hovered&&!musicbox.sidebarExpanded;ToolTip.text:qsTr("Nueva playlist");onClicked:newPlaylistDialog.open()
    background:Rectangle{radius:musicbox.sidebarExpanded?18:14;color:sidebarNewPlBtn.hovered?Mb.Theme.cardHover:w.card;border.width:1;border.color:w.line;Behavior on color{ColorAnimation{duration:120}}}
    contentItem:Item{
     Row{anchors.centerIn:parent;spacing:8
      Icon{objectName:"sidebarNewPlaylistIcon";anchors.verticalCenter:parent.verticalCenter;source:"icons/plus.svg";size:15}
      Label{anchors.verticalCenter:parent.verticalCenter;visible:musicbox.sidebarExpanded;text:qsTr("Nueva playlist");color:w.fg;font.pixelSize:12;font.bold:true}
     }
    }
   }
   ListView{id:sidebarPlaylistsList;objectName:"sidebarPlaylistsList";Layout.fillWidth:true;Layout.fillHeight:true;Layout.topMargin:2;clip:true;spacing:musicbox.sidebarExpanded?2:6;model:musicbox.sidebarPlaylists
    delegate:AbstractButton{id:sidePlItem;width:ListView.view.width;height:musicbox.sidebarExpanded?46:44;hoverEnabled:true
     readonly property bool activePl:w.page===1&&w.libraryPlaylist===modelData.name
     ToolTip.visible:hovered&&!musicbox.sidebarExpanded;ToolTip.text:modelData.name+" · "+(modelData.subtitle||"")+((modelData.plays||0)>0?" · 🎧 "+modelData.plays:"")
     onClicked:{w.page=1;w.openLibraryCollection("playlist",modelData.name)}
     background:Rectangle{x:musicbox.sidebarExpanded?0:Math.round((parent.width-44)/2);width:musicbox.sidebarExpanded?parent.width:44;height:parent.height;radius:musicbox.sidebarExpanded?10:12;color:sidePlItem.activePl?Mb.Theme.accentSoft:(sidePlItem.hovered?Mb.Theme.cardHover:"transparent");border.width:!musicbox.sidebarExpanded&&sidePlItem.activePl?1.5:0;border.color:w.accent;Behavior on color{ColorAnimation{duration:110}}}
     contentItem:Item{
      RowLayout{visible:musicbox.sidebarExpanded;anchors.fill:parent;anchors.leftMargin:8;anchors.rightMargin:8;spacing:10
       RoundedArtwork{Layout.preferredWidth:34;Layout.preferredHeight:34;radius:8;color:modelData.isFavorites&&!modelData.thumbnail?Mb.Theme.accentSoft:w.card;clip:true
        Image{id:spThumbExp;anchors.fill:parent;source:modelData.thumbnail||"";fillMode:Image.PreserveAspectCrop;asynchronous:true}
        Icon{anchors.centerIn:parent;visible:spThumbExp.status!==Image.Ready;source:modelData.isFavorites?"icons/heart_filled.svg":"icons/playlist.svg";size:16;customColor:modelData.isFavorites?w.accent:""}
       }
       ColumnLayout{Layout.fillWidth:true;spacing:1
        Label{Layout.fillWidth:true;text:modelData.name||"";color:sidePlItem.activePl?w.accent:w.fg;font.pixelSize:12;font.bold:sidePlItem.activePl;elide:Text.ElideRight}
        Label{Layout.fillWidth:true;text:(modelData.subtitle||"")+((modelData.plays||0)>0?" · 🎧 "+modelData.plays:"");color:w.muted;font.pixelSize:11;elide:Text.ElideRight}
       }
      }
      RoundedArtwork{visible:!musicbox.sidebarExpanded;anchors.centerIn:parent;width:36;height:36;radius:8;color:modelData.isFavorites&&!modelData.thumbnail?Mb.Theme.accentSoft:w.card;clip:true
       Image{id:spThumbCol;anchors.fill:parent;source:modelData.thumbnail||"";fillMode:Image.PreserveAspectCrop;asynchronous:true}
       Icon{anchors.centerIn:parent;visible:spThumbCol.status!==Image.Ready;source:modelData.isFavorites?"icons/heart_filled.svg":"icons/playlist.svg";size:17;customColor:modelData.isFavorites?w.accent:""}
      }
     }
    }
   }
   AbstractButton {
    id: sidebarConnectBtn
    objectName: "sidebarConnectButton"
    visible: musicbox.authenticated && !w.sidePlayerVisible && !bottomPlayer.visible && !w.expanded
    Layout.preferredWidth: musicbox.sidebarExpanded ? -1 : 44
    Layout.preferredHeight: 40
    Layout.fillWidth: musicbox.sidebarExpanded
    Layout.alignment: Qt.AlignHCenter
    hoverEnabled: true
    Accessible.name: qsTr("Dispositivos")
    ToolTip.visible: hovered && !musicbox.sidebarExpanded
    ToolTip.text: musicbox.connectRemoteActive ? (qsTr("Escuchando en ") + musicbox.connectDeviceName) : qsTr("Dispositivos")
    onClicked: connectPopup.visible ? connectPopup.close() : connectPopup.open()
    background: Rectangle {
     radius: 12
     color: sidebarConnectBtn.hovered ? Mb.Theme.cardHover : "transparent"
     Behavior on color { ColorAnimation { duration: 110 } }
    }
    contentItem: Item {
     Item {
      anchors.verticalCenter: parent.verticalCenter
      x: musicbox.sidebarExpanded ? 12 : Math.round((parent.width - width) / 2)
      width: 24; height: 24
      Icon { anchors.centerIn: parent; source: musicbox.connectDeviceIcon; customColor: musicbox.connectRemoteActive ? w.accent : (musicbox.connectOtherCount > 0 ? w.fg : w.muted); size: 18 }
      Rectangle { visible: musicbox.connectRemoteActive || musicbox.connectOtherCount > 0; width: 6; height: 6; radius: 3; color: w.accent; anchors.right: parent.right; anchors.top: parent.top; border.width: 1; border.color: w.panel }
     }
     Text {
      visible: musicbox.sidebarExpanded
      anchors.left: parent.left; anchors.leftMargin: 44; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
      text: musicbox.connectOtherCount > 0 ? (qsTr("Dispositivos") + " (" + musicbox.connectOtherCount + ")") : qsTr("Dispositivos")
      color: musicbox.connectOtherCount > 0 ? w.fg : w.muted
      font.pixelSize: 12; font.bold: musicbox.connectOtherCount > 0; elide: Text.ElideRight
     }
    }
   }
   Button {
    id: accountButton
    visible: musicbox.authenticated
    implicitWidth: 44
    implicitHeight: 44
    Layout.preferredWidth: musicbox.sidebarExpanded ? -1 : 44
    Layout.preferredHeight: 44
    Layout.fillWidth: musicbox.sidebarExpanded
    Layout.alignment: Qt.AlignHCenter
    leftPadding: 0
    rightPadding: 0
    hoverEnabled: true
    flat: true
    Accessible.name: qsTr("Configuración")
    ToolTip.visible: hovered && !musicbox.sidebarExpanded
    ToolTip.text: Accessible.name
    onClicked: settingsDialog.open()
    contentItem: Item {
     AccountAvatar {
      objectName: "sidebarAccountAvatar"
      anchors.verticalCenter: parent.verticalCenter
      x: musicbox.sidebarExpanded ? 10 : Math.round((parent.width - width) / 2)
      width: 32
      height: width
      Behavior on x { NumberAnimation { duration: 210; easing.type: Easing.OutCubic } }
     }
     Text {
      visible: musicbox.sidebarExpanded
      anchors.left: parent.left
      anchors.leftMargin: 52
      anchors.verticalCenter: parent.verticalCenter
      text: qsTr("Configuración")
      color: accountButton.hovered ? w.fg : w.muted
      font.pixelSize: 13
      Behavior on color { ColorAnimation { duration: 120 } }
     }
    }
    background: Rectangle {
     radius: 12
     color: accountButton.hovered ? Mb.Theme.adaptiveColor(musicbox.darkMode ? "#24262C" : "#E9EEF5") : "transparent"
     Behavior on color { ColorAnimation { duration: 110 } }
    }
   }
  }IconButton{z:20;anchors.right:parent.right;anchors.rightMargin:-17;anchors.top:parent.top;anchors.topMargin:74;iconSource:musicbox.sidebarExpanded?"icons/sidebar_collapse.svg":"icons/sidebar_expand.svg";iconSize:16;ToolTip.visible:hovered;ToolTip.text:musicbox.sidebarExpanded?qsTr("Contraer panel"):qsTr("Expandir panel");background:Rectangle{radius:10;color:parent.hovered?(musicbox.darkMode?Mb.Theme.adaptiveColor("#2A2B31"):Mb.Theme.adaptiveColor("#E4E9F0")):w.panel;border.width:1;border.color:musicbox.darkMode?Mb.Theme.adaptiveColor("#303137"):Mb.Theme.adaptiveColor("#D8DDE5");Behavior on color{ColorAnimation{duration:110}}}onClicked:musicbox.toggleSidebar()}}
  Rectangle{Layout.fillWidth:true;Layout.fillHeight:true;color:w.panel;Rectangle{x:contentStack.x;y:contentStack.y;width:parent.width-x;height:contentStack.height;color:w.color;radius:24;topRightRadius:0;bottomRightRadius:0}ColumnLayout{anchors.fill:parent;spacing:0
   StackLayout{id:contentStack;objectName:"contentStack";Layout.fillWidth:true;Layout.fillHeight:true;Layout.rightMargin:w.sideLayout?(w.effectiveSidePlayerWidth+w.sideDrawerWidth):0;Behavior on Layout.rightMargin{enabled:w.sidePlayerDragWidth<0;NumberAnimation{duration:220;easing.type:Easing.OutCubic}}currentIndex:w.page
    Item{ColumnLayout{anchors.fill:parent;anchors.margins:contentStack.width<640?18:(contentStack.width<880?22:34);spacing:16;Heading{text:qsTr("Inicio")}Rectangle{id:searchBar;objectName:"homeSearchCard";Layout.fillWidth:true;height:58;radius:18;color:w.card;border.width:1;border.color:search.activeFocus?w.accent:"transparent";Behavior on border.color{ColorAnimation{duration:140}}RowLayout{anchors.fill:parent;anchors.margins:7;spacing:8;Icon{source:"icons/search.svg";size:19}CenterField{id:search;embedded:true;objectName:"homeSearchField";Layout.fillWidth:true;placeholderText:qsTr("Canción, artista o enlace");onActiveFocusChanged:if(activeFocus&&musicbox.recentQueries.length)recentSearchPopup.open();onTextEdited:{musicbox.scheduleSearch(text);recentSearchPopup.close()}onAccepted:{recentSearchPopup.close();musicbox.search(text)}Keys.onEscapePressed:recentSearchPopup.close();Keys.onDownPressed:{recentSearchPopup.open();recentSearchList.forceActiveFocus();recentSearchList.currentIndex=0}}IconButton{visible:search.text.length;iconSource:"icons/close.svg";iconSize:16;onClicked:{search.clear();musicbox.clearSearch();search.forceActiveFocus();recentSearchPopup.open()}}CenterButton{Layout.preferredWidth:contentStack.width<460?78:104;text:qsTr("Buscar");highlighted:true;onClicked:{recentSearchPopup.close();musicbox.search(search.text)}background:Rectangle{radius:22;color:parent.down?Mb.Theme.accentPressed:(parent.hovered?Mb.Theme.accentHover:w.accent);Behavior on color{ColorAnimation{duration:110}}}}}
     Popup{id:recentSearchPopup;y:searchBar.height+6;width:searchBar.width;padding:8;focus:false;closePolicy:Popup.CloseOnEscape|Popup.CloseOnPressOutside
      background:Rectangle{radius:18;color:w.card;border.width:1;border.color:w.line}
      contentItem:ColumnLayout{spacing:4
       RowLayout{Layout.fillWidth:true;Label{Layout.fillWidth:true;leftPadding:12;text:qsTr("Búsquedas recientes");color:w.muted;font.pixelSize:12}ToolButton{text:qsTr("Limpiar");onClicked:{musicbox.clearRecentQueries();recentSearchPopup.close()}}}
       ListView{id:recentSearchList;Layout.fillWidth:true;Layout.preferredHeight:Math.min(contentHeight,264);clip:true;model:musicbox.recentQueries.filter(function(query){return query.toLowerCase().indexOf(search.text.toLowerCase())>=0});spacing:2;currentIndex:-1
        function choose(query){search.text=query;recentSearchPopup.close();musicbox.search(query)}
        Keys.onReturnPressed:if(currentIndex>=0)choose(model[currentIndex])
        Keys.onEnterPressed:if(currentIndex>=0)choose(model[currentIndex])
        Keys.onEscapePressed:{recentSearchPopup.close();search.forceActiveFocus()}
        delegate:ItemDelegate{width:recentSearchList.width;height:44;highlighted:ListView.isCurrentItem;hoverEnabled:true;onClicked:recentSearchList.choose(modelData)
         background:Rectangle{radius:12;color:parent.hovered||parent.highlighted?w.line:"transparent"}
         contentItem:RowLayout{spacing:12;Icon{source:"icons/history.svg";size:17}Label{Layout.fillWidth:true;text:modelData;color:w.fg;elide:Text.ElideRight;font.pixelSize:13}}}
       }
      }
     }
    }Mb.TabStrip{objectName:"searchFilterTabs";Layout.fillWidth:true;Layout.maximumWidth:implicitWidth;visible:search.text.trim().length>=2;tabs:[{key:"all",text:qsTr("Todos")},{key:"songs",text:qsTr("Canciones")},{key:"videos",text:qsTr("Videos")},{key:"albums",text:qsTr("Álbumes")},{key:"artists",text:qsTr("Artistas")},{key:"playlists",text:qsTr("Playlists")}];current:musicbox.searchFilter;onPicked:function(key){musicbox.setSearchFilter(key)}}RowLayout{Layout.fillWidth:true;visible:musicbox.busy;spacing:10;Mb.Spinner{objectName:"searchLoadingSpinner";size:22;running:musicbox.busy}Label{text:qsTr("Buscando…");color:w.muted;font.pixelSize:12}}Item{Layout.fillWidth:true;Layout.fillHeight:true
      ListView{objectName:"searchResultsList";anchors.fill:parent;visible:musicbox.searchResults.length>0&&!musicbox.busy;rightMargin:4;model:musicbox.searchResults;spacing:8;clip:true;delegate:RowItem{itemData:modelData;web:true}
       // Scroll infinito (como en Android): al acercarse al final se pide la página siguiente; se vuelve a evaluar si la lista sigue corta.
       function maybeLoadMore(){if(count>0&&musicbox.searchHasMore&&(atYEnd||(contentHeight>0&&contentY+height>=contentHeight-360)))musicbox.loadMoreSearch()}
       onAtYEndChanged:maybeLoadMore()
       onContentYChanged:maybeLoadMore()
       onCountChanged:Qt.callLater(maybeLoadMore)
       footer:Item{width:ListView.view?ListView.view.width:0;height:musicbox.searchLoadingMore?48:0;visible:musicbox.searchLoadingMore;Mb.Spinner{anchors.centerIn:parent;size:22;running:musicbox.searchLoadingMore}}
       ScrollBar.vertical:SolidBar{}}
      GridView{objectName:"searchArtistGrid";anchors.fill:parent;visible:musicbox.searchArtists.length>0&&!musicbox.busy;model:musicbox.searchArtists;cellWidth:132;cellHeight:168;clip:true;delegate:Item{width:132;height:168;ArtistBubble{anchors.horizontalCenter:parent.horizontalCenter;y:8;artist:modelData}}ScrollBar.vertical:SolidBar{}}
      ListView{anchors.fill:parent;visible:musicbox.busy;rightMargin:4;model:7;spacing:8;clip:true;interactive:false;delegate:SkeletonRow{}}
      ScrollView{id:discovery;anchors.fill:parent;visible:musicbox.searchResults.length===0&&musicbox.searchArtists.length===0&&!musicbox.busy;clip:true;contentWidth:availableWidth;ScrollBar.vertical:SolidBar{policy:ScrollBar.AsNeeded}ColumnLayout{width:discovery.availableWidth-12;spacing:24
       ListView {
        objectName: "pinnedPlaylistsRow"
        Layout.fillWidth: true
        Layout.preferredHeight: 56
        visible: count > 0
        orientation: ListView.Horizontal
        spacing: 10
        clip: true
        model: musicbox.pinnedPlaylists
        readonly property int cardWidth: 176
        leftMargin: Math.max(0, (width - count * cardWidth - Math.max(0, count - 1) * spacing) / 2)
        rightMargin: leftMargin
        delegate: AbstractButton {
         objectName: "pinnedPlaylistButton"
         width: ListView.view.cardWidth
         height: 56
         padding: 8
         leftPadding: 10
         rightPadding: 10
         hoverEnabled: true
         Accessible.name: modelData.name
         onClicked: w.openLibraryCollection("playlist", modelData.name)
         ToolTip.visible: hovered
         ToolTip.text: modelData.name
         background: Rectangle {
          radius: 14
          color: parent.hovered ? (musicbox.darkMode ? Mb.Theme.adaptiveColor("#292B31") : Mb.Theme.adaptiveColor("#DEE8F3")) : w.card
          border.width: 1
          border.color: w.line
         }
         contentItem: RowLayout {
          spacing: 10
          RoundedArtwork {
           Layout.preferredWidth: 40
           Layout.preferredHeight: 40
           radius: 9
           color: w.panel
           clip: true
           Image {
            id: pinnedCover
            anchors.fill: parent
            source: modelData.thumbnail || ""
            fillMode: Image.PreserveAspectCrop
            asynchronous: true
           }
           Icon {
            anchors.centerIn: parent
            source: "icons/playlist.svg"
            size: 20
            visible: pinnedCover.status !== Image.Ready
           }
          }
          Label {
           Layout.fillWidth: true
           text: modelData.name
           color: w.fg
           font.bold: true
           font.pixelSize: 13
           elide: Text.ElideRight
          }
         }
        }
       }
       Mb.HomeSkeleton{Layout.fillWidth:true;visible:opacity>0;opacity:musicbox.homeLoading?1:0;Behavior on opacity{NumberAnimation{duration:260}}}
       Repeater {
        model: [qsTr("Hecho para ti"), qsTr("Mixes rápidos"), qsTr("Vuelve a escuchar")]
        delegate: ColumnLayout {
         id: homeMixSection
         required property int index
         required property string modelData
         readonly property var mixes: musicbox.homeMixes.filter(mix => index === 0 ? mix.key === "weekly"
             : index === 2 ? mix.key === "most-played" || mix.key === "favorites"
             : mix.key !== "weekly" && mix.key !== "most-played" && mix.key !== "favorites")
         Layout.fillWidth: true
         visible: mixes.length > 0 && !musicbox.homeLoading
         spacing: 8
         Label { text: homeMixSection.modelData; color: w.fg; font.pixelSize: 17; font.bold: true }
         ListView {
          Layout.fillWidth: true
          Layout.preferredHeight: 252
          objectName: "homeMixRow"
          orientation: ListView.Horizontal
          clip: true
          spacing: 16
          boundsBehavior: Flickable.StopAtBounds
          model: homeMixSection.mixes
          delegate: ItemDelegate {
           id: mixCard
           required property var modelData
           readonly property var covers: {
            var seen = [], list = modelData.tracks || []
            for (var i = 0; i < list.length && seen.length < 4; ++i)
             if (list[i].thumbnail && seen.indexOf(list[i].thumbnail) < 0) seen.push(list[i].thumbnail)
            return seen.length >= 4 ? seen : seen.slice(0, 1)
           }
           readonly property string countText: modelData.tracks.length === 1 ? qsTr("1 canción") : qsTr("%1 canciones").arg(modelData.tracks.length)
           objectName: "homeMixCard"
           width: 176
           height: 248
           padding: 0
           hoverEnabled: true
           Accessible.name: modelData.title + ", " + countText
           onClicked: musicbox.openHomeMix(modelData.key)
           background: Item {}
           contentItem: ColumnLayout {
            spacing: 3
            RoundedArtwork {
             Layout.preferredWidth: 176
             Layout.preferredHeight: 176
             Layout.bottomMargin: 6
             radius: 12
             clip: true
             gradient: Gradient {
              orientation: Gradient.Vertical
              GradientStop { position: 0; color: Qt.darker(w.accent, 1.6) }
              GradientStop { position: 1; color: w.card }
             }
             Grid {
              anchors.fill: parent
              columns: mixCard.covers.length >= 4 ? 2 : 1
              Repeater {
               model: mixCard.covers
               delegate: Image {
                required property string modelData
                width: mixCard.covers.length >= 4 ? 88 : 176
                height: width
                source: modelData
                sourceSize.width: width * 2
                sourceSize.height: height * 2
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
               }
              }
             }
             Icon {
              anchors.centerIn: parent
              visible: mixCard.covers.length === 0
              source: "icons/playlist.svg"
              size: 40
             }
             Rectangle {
              objectName: "homeMixPlayButton"
              anchors.right: parent.right
              anchors.bottom: parent.bottom
              anchors.margins: 10
              width: 40
              height: 40
              radius: 20
              color: mixPlayMouse.containsMouse ? Mb.Theme.accentHover : w.accent
              opacity: mixCard.hovered || mixCard.activeFocus || mixPlayMouse.containsMouse ? 1 : 0
              Behavior on opacity { NumberAnimation { duration: 160 } }
              Icon { anchors.centerIn: parent; source: "icons/play.svg"; size: 18 }
              MouseArea {
               id: mixPlayMouse
               anchors.fill: parent
               hoverEnabled: true
               cursorShape: Qt.PointingHandCursor
               onClicked: function(mouse) { mouse.accepted = true; musicbox.playHomeMix(modelData.key) }
              }
             }
            }
            Label { Layout.fillWidth: true; text: modelData.title; color: w.fg; font.bold: true; font.pixelSize: 14; elide: Text.ElideRight }
            Label {
             Layout.fillWidth: true
             text: modelData.description ? modelData.description + " · " + mixCard.countText : mixCard.countText
             color: w.muted
             font.pixelSize: 12
             wrapMode: Text.WordWrap
             maximumLineCount: 2
             elide: Text.ElideRight
            }
           }
          }
         }
        }
       }
       ColumnLayout{Layout.fillWidth:true;visible:musicbox.forYouArtists.length>0&&!musicbox.homeLoading;opacity:musicbox.homeLoading?0:1;Behavior on opacity{NumberAnimation{duration:420;easing.type:Easing.OutCubic}}spacing:8;Label{text:qsTr("Artistas para ti");color:w.fg;font.pixelSize:17;font.bold:true}ListView{Layout.fillWidth:true;Layout.preferredHeight:156;orientation:ListView.Horizontal;spacing:6;clip:true;model:musicbox.forYouArtists;delegate:ArtistBubble{artist:modelData}}}
       ColumnLayout{Layout.fillWidth:true;visible:(musicbox.forYou.length>0||musicbox.forYouLoading||musicbox.forYouMode==="offline")&&!musicbox.homeLoading;opacity:musicbox.homeLoading?0:1;Behavior on opacity{NumberAnimation{duration:420;easing.type:Easing.OutCubic}}spacing:12
        RowLayout{Layout.fillWidth:true;spacing:10;ColumnLayout{spacing:1;Label{text:qsTr("Para ti");color:w.fg;font.pixelSize:17;font.bold:true}Label{visible:text.length>0;text:musicbox.forYouMode==="seeds"?qsTr("Según lo que escuchas"):(musicbox.forYouMode==="queries"?qsTr("Según tus búsquedas"):(musicbox.forYouMode==="trending"?qsTr("Para empezar a descubrir"):""));color:w.muted;font.pixelSize:12}}Item{Layout.fillWidth:true}IconButton{iconSource:"icons/refresh.svg";iconSize:16;enabled:!musicbox.forYouLoading;ToolTip.visible:hovered;ToolTip.text:qsTr("Actualizar recomendaciones");onClicked:musicbox.refreshForYou()}}
        GridLayout{id:forYouGrid;Layout.fillWidth:true;visible:musicbox.forYou.length>0;columnSpacing:12;rowSpacing:12;columns:Math.max(1,Math.floor(Math.max(1,discovery.availableWidth)/164))
         Repeater{model:musicbox.forYou;delegate:ForYouCard{itemData:modelData}}}
        GridLayout{Layout.fillWidth:true;visible:musicbox.forYou.length===0&&musicbox.forYouLoading;columnSpacing:12;rowSpacing:12;columns:forYouGrid.columns
         Repeater{model:6;delegate:Rectangle{Layout.fillWidth:true;Layout.preferredWidth:172;Layout.maximumWidth:216;height:252;radius:16;color:w.card;Shimmer{x:8;y:8;width:parent.width-16;height:156;cornerRadius:12}Shimmer{x:12;y:174;width:Math.min(120,parent.width-24);height:13;cornerRadius:6}Shimmer{x:12;y:196;width:Math.min(80,parent.width-24);height:11;cornerRadius:5}}}}
        RowLayout{Layout.fillWidth:true;visible:musicbox.forYou.length===0&&!musicbox.forYouLoading&&musicbox.forYouMode==="offline";spacing:10;Label{Layout.fillWidth:true;text:qsTr("No se pudieron cargar las recomendaciones. Revisa tu conexión.");color:w.muted;wrapMode:Text.WordWrap}CenterButton{text:qsTr("Reintentar");onClicked:musicbox.refreshForYou();background:Rectangle{radius:22;color:parent.hovered?(musicbox.darkMode?Mb.Theme.adaptiveColor("#292B31"):Mb.Theme.adaptiveColor("#E7EDF5")):w.card;border.width:1;border.color:w.line}}}}
       ColumnLayout{Layout.fillWidth:true;visible:musicbox.topCollections.length>0&&!musicbox.homeLoading;opacity:musicbox.homeLoading?0:1;Behavior on opacity{NumberAnimation{duration:420;easing.type:Easing.OutCubic}}spacing:10;Label{text:qsTr("Tus carpetas más escuchadas");color:w.fg;font.pixelSize:17;font.bold:true}ListView{Layout.fillWidth:true;Layout.preferredHeight:96;orientation:ListView.Horizontal;spacing:10;clip:true;model:musicbox.topCollections;delegate:Rectangle{width:210;height:88;radius:16;color:collectionMouse.containsMouse?(musicbox.darkMode?Mb.Theme.adaptiveColor("#292B31"):Mb.Theme.adaptiveColor("#E7EDF5")):w.card;RowLayout{anchors.fill:parent;anchors.margins:10;RoundedArtwork{Layout.preferredWidth:58;Layout.preferredHeight:58;radius:10;color:Mb.Theme.adaptiveColor("#283140");clip:true;Image{id:collectionCover;anchors.fill:parent;source:modelData.thumbnail||"";fillMode:Image.PreserveAspectCrop;asynchronous:true}Shimmer{anchors.fill:parent;cornerRadius:12;visible:collectionCover.status===Image.Loading}Icon{anchors.centerIn:parent;visible:!modelData.thumbnail;source:"icons/music.svg";size:21}}ColumnLayout{Layout.fillWidth:true;Label{Layout.fillWidth:true;text:modelData.name;color:w.fg;font.bold:true;elide:Text.ElideRight}Label{Layout.fillWidth:true;text:modelData.subtitle;color:w.muted;font.pixelSize:11;elide:Text.ElideRight}}}MouseArea{id:collectionMouse;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:{w.page=1;w.libraryFolder=modelData.name;musicbox.setLibraryFolder(modelData.name)}}}}}
       ColumnLayout{Layout.fillWidth:true;visible:musicbox.recentPlayed.length>0&&!musicbox.homeLoading;opacity:musicbox.homeLoading?0:1;Behavior on opacity{NumberAnimation{duration:420;easing.type:Easing.OutCubic}}spacing:12;Label{text:qsTr("Escuchadas recientemente");color:w.fg;font.pixelSize:17;font.bold:true}GridLayout{objectName:"recentPlayedGrid";Layout.fillWidth:true;columnSpacing:12;rowSpacing:12;columns:forYouGrid.columns;Repeater{model:musicbox.recentPlayed.slice(0,12);delegate:RecentCard{itemData:modelData}}}}
       ColumnLayout{Layout.fillWidth:true;visible:musicbox.topPlayed.length>0&&!musicbox.homeLoading;opacity:musicbox.homeLoading?0:1;Behavior on opacity{NumberAnimation{duration:420;easing.type:Easing.OutCubic}}spacing:10;Label{text:qsTr("Más escuchadas en tu biblioteca");color:w.fg;font.pixelSize:17;font.bold:true}Repeater{model:musicbox.topPlayed;delegate:RowItem{Layout.fillWidth:true;itemData:modelData}}}
       Item{Layout.fillWidth:true;Layout.preferredHeight:160;visible:!musicbox.homeLoading&&musicbox.forYou.length===0&&!musicbox.forYouLoading&&musicbox.recentQueries.length===0&&musicbox.topCollections.length===0&&musicbox.recentPlayed.length===0&&musicbox.topPlayed.length===0;Empty{emptyTitle:qsTr("Busca algo para escuchar");detailText:qsTr("Tu actividad aparecerá aquí")}}
      }}}}
      Rectangle{id:artistPage;anchors.fill:parent;z:20;visible:musicbox.artistOpen;color:w.color;opacity:visible?1:0;Behavior on opacity{NumberAnimation{duration:160}}
       MouseArea{anchors.fill:parent;acceptedButtons:Qt.AllButtons;onWheel:function(wheel){wheel.accepted=true}}
       ScrollView{id:artistScroll;anchors.fill:parent;clip:true;contentWidth:availableWidth;ScrollBar.vertical:SolidBar{policy:ScrollBar.AsNeeded}
        ColumnLayout{width:artistScroll.availableWidth-(contentStack.width<640?36:(contentStack.width<880?44:68));x:contentStack.width<640?18:(contentStack.width<880?22:34);spacing:22
         Item{Layout.preferredHeight:12}
         RowLayout{Layout.fillWidth:true;spacing:18
          IconButton{iconSource:"icons/back.svg";iconSize:20;implicitWidth:44;implicitHeight:44;ToolTip.visible:hovered;ToolTip.text:qsTr("Volver");onClicked:musicbox.closeArtist()}
          Item{Layout.preferredWidth:128;Layout.preferredHeight:128
           Rectangle{anchors.fill:parent;radius:64;color:w.card}
           Image{id:artistImg;anchors.fill:parent;source:musicbox.artistPhoto;fillMode:Image.PreserveAspectCrop;asynchronous:true;visible:false}
           Rectangle{id:artistMask;anchors.fill:parent;radius:64;layer.enabled:true;visible:false}
           MultiEffect{anchors.fill:parent;source:artistImg;maskEnabled:true;maskSource:artistMask;visible:artistImg.status===Image.Ready}
           Label{anchors.centerIn:parent;visible:artistImg.status!==Image.Ready;text:(musicbox.artistName||"?").charAt(0).toUpperCase();color:w.muted;font.pixelSize:48;font.bold:true}
           Rectangle{anchors.fill:parent;radius:64;color:"transparent";border.width:3;border.color:w.accent}}
          ColumnLayout{Layout.fillWidth:true;spacing:4
           Label{Layout.fillWidth:true;text:musicbox.artistName;color:w.fg;font.pixelSize:32;font.bold:true;elide:Text.ElideRight}
           Label{visible:text.length>0;text:musicbox.artistSubscribers?qsTr("%1 suscriptores").arg(musicbox.artistSubscribers):"";color:w.muted;font.pixelSize:13}
           RowLayout{Layout.topMargin:8;spacing:10
            CenterButton{visible:musicbox.artistTopSongs.length>0;implicitWidth:150;text:qsTr("Reproducir");highlighted:true;onClicked:musicbox.playOnlineList(musicbox.artistAllSongs.length>0?musicbox.artistAllSongs:musicbox.artistTopSongs,0);background:Rectangle{radius:22;color:parent.down?Mb.Theme.accentPressed:(parent.hovered?Mb.Theme.accentHover:w.accent);Behavior on color{ColorAnimation{duration:110}}}}}}}
         Label{visible:musicbox.artistError.length>0;Layout.fillWidth:true;text:musicbox.artistError;color:w.muted;wrapMode:Text.WordWrap}
         ColumnLayout{Layout.fillWidth:true;visible:musicbox.artistLoading;spacing:8;Repeater{model:5;delegate:Rectangle{Layout.fillWidth:true;height:74;radius:16;color:w.card;Shimmer{x:10;y:11;width:52;height:52;cornerRadius:12}Shimmer{x:74;y:16;width:200;height:15;cornerRadius:7}Shimmer{x:74;y:43;width:120;height:11;cornerRadius:6}}}}
         ColumnLayout{Layout.fillWidth:true;visible:musicbox.artistTopSongs.length>0;spacing:10
          Label{text:qsTr("Canciones más escuchadas");color:w.fg;font.pixelSize:19;font.bold:true}
          Repeater{model:musicbox.artistTopSongs;delegate:RowItem{Layout.fillWidth:true;itemData:modelData;web:true;onlineList:musicbox.artistTopSongs;onlineIndex:index}}
          CenterButton{visible:musicbox.artistCanLoadAll||musicbox.artistAllLoading;enabled:!musicbox.artistAllLoading;implicitWidth:260;text:musicbox.artistAllLoading?qsTr("Cargando canciones…"):qsTr("Ver todas sus canciones");onClicked:musicbox.loadAllArtistSongs();background:Rectangle{radius:22;color:parent.hovered?(musicbox.darkMode?Mb.Theme.adaptiveColor("#292B31"):Mb.Theme.adaptiveColor("#E7EDF5")):w.card;border.width:1;border.color:w.line}}}
         ColumnLayout{Layout.fillWidth:true;visible:musicbox.artistAllSongs.length>0;spacing:10
          Label{text:qsTr("Todas sus canciones")+"  ·  "+musicbox.artistAllSongs.length;color:w.fg;font.pixelSize:19;font.bold:true}
          Repeater{model:musicbox.artistAllSongs;delegate:RowItem{Layout.fillWidth:true;itemData:modelData;web:true;onlineList:musicbox.artistAllSongs;onlineIndex:index}}}
         ColumnLayout{Layout.fillWidth:true;visible:musicbox.artistAlbums.length>0;spacing:10
          Label{text:qsTr("Álbumes");color:w.fg;font.pixelSize:19;font.bold:true}
          ListView{Layout.fillWidth:true;Layout.preferredHeight:214;orientation:ListView.Horizontal;spacing:12;clip:true;model:musicbox.artistAlbums;delegate:AlbumCard{album:modelData}}}
         ColumnLayout{Layout.fillWidth:true;visible:musicbox.artistSingles.length>0;spacing:10
          Label{text:qsTr("Sencillos y EPs");color:w.fg;font.pixelSize:19;font.bold:true}
          ListView{Layout.fillWidth:true;Layout.preferredHeight:214;orientation:ListView.Horizontal;spacing:12;clip:true;model:musicbox.artistSingles;delegate:AlbumCard{album:modelData}}}
         Item{Layout.preferredHeight:30}}}}
      Rectangle{id:albumPage;anchors.fill:parent;z:30;visible:musicbox.albumOpen;color:w.color;opacity:visible?1:0;Behavior on opacity{NumberAnimation{duration:160}}
       MouseArea{anchors.fill:parent;acceptedButtons:Qt.AllButtons;onWheel:function(wheel){wheel.accepted=true}}
       ScrollView{id:albumScroll;anchors.fill:parent;clip:true;contentWidth:availableWidth;ScrollBar.vertical:SolidBar{policy:ScrollBar.AsNeeded}
        ColumnLayout{width:albumScroll.availableWidth-(contentStack.width<640?36:(contentStack.width<880?44:68));x:contentStack.width<640?18:(contentStack.width<880?22:34);spacing:20
         Item{Layout.preferredHeight:12}
         RowLayout{Layout.fillWidth:true;spacing:18
          IconButton{iconSource:"icons/back.svg";iconSize:20;implicitWidth:44;implicitHeight:44;ToolTip.visible:hovered;ToolTip.text:qsTr("Volver");onClicked:musicbox.closeAlbum()}
          Item{Layout.preferredWidth:150;Layout.preferredHeight:150
           Image{id:albumImg;anchors.fill:parent;source:musicbox.albumThumbnail;fillMode:Image.PreserveAspectCrop;asynchronous:true;visible:false}
           Rectangle{id:albumMask;anchors.fill:parent;radius:16;layer.enabled:true;visible:false}
           MultiEffect{anchors.fill:parent;source:albumImg;maskEnabled:true;maskSource:albumMask;visible:albumImg.status===Image.Ready}
           Shimmer{anchors.fill:parent;cornerRadius:16;visible:albumImg.status!==Image.Ready}}
          ColumnLayout{Layout.fillWidth:true;spacing:4
           Label{Layout.fillWidth:true;text:musicbox.albumTitle;color:w.fg;font.pixelSize:28;font.bold:true;wrapMode:Text.WordWrap;maximumLineCount:2;elide:Text.ElideRight}
           Label{text:musicbox.albumArtist+(musicbox.albumYear?"  ·  "+musicbox.albumYear:"");color:w.muted;font.pixelSize:14}
           CenterButton{Layout.topMargin:8;visible:musicbox.albumTracks.length>0;implicitWidth:180;text:musicbox.albumKind==="playlist"?qsTr("Reproducir playlist"):qsTr("Reproducir álbum");highlighted:true;onClicked:musicbox.playOnlineList(musicbox.albumTracks,0);background:Rectangle{radius:22;color:parent.down?Mb.Theme.accentPressed:(parent.hovered?Mb.Theme.accentHover:w.accent);Behavior on color{ColorAnimation{duration:110}}}}}}
         ColumnLayout{Layout.fillWidth:true;visible:musicbox.albumLoading;spacing:8;Repeater{model:6;delegate:Rectangle{Layout.fillWidth:true;height:74;radius:16;color:w.card;Shimmer{x:10;y:11;width:52;height:52;cornerRadius:12}Shimmer{x:74;y:16;width:200;height:15;cornerRadius:7}}}}
         ColumnLayout{Layout.fillWidth:true;spacing:10;Repeater{model:musicbox.albumTracks;delegate:RowItem{Layout.fillWidth:true;itemData:modelData;web:true;onlineList:musicbox.albumTracks;onlineIndex:index}}}
         Item{Layout.preferredHeight:30}}}}
      Rectangle{id:mixPage;objectName:"mixPage";anchors.fill:parent;z:25;visible:musicbox.mixOpen;color:w.color;opacity:visible?1:0;Behavior on opacity{NumberAnimation{duration:160}}
       readonly property var mixCovers:{
        var seen=[],list=musicbox.mixTracks||[]
        for(var i=0;i<list.length&&seen.length<4;++i)
         if(list[i].thumbnail&&seen.indexOf(list[i].thumbnail)<0)seen.push(list[i].thumbnail)
        return seen.length>=4?seen:seen.slice(0,1)
       }
       readonly property string mixMeta:{
        var list=musicbox.mixTracks||[]
        var countText=list.length===1?qsTr("1 canción"):qsTr("%1 canciones").arg(list.length)
        var secs=0
        for(var i=0;i<list.length;++i)secs+=(list[i].duration||0)
        var mins=Math.round(secs/60)
        var dur=mins>=60?(Math.floor(mins/60)+" h "+(mins%60)+" min"):(mins>0?(mins+" min"):"")
        var parts=[]
        if(musicbox.mixDescription)parts.push(musicbox.mixDescription)
        parts.push(countText)
        if(dur)parts.push(dur)
        return parts.join("  ·  ")
       }
       MouseArea{anchors.fill:parent;acceptedButtons:Qt.AllButtons;onWheel:function(wheel){wheel.accepted=true}}
       ScrollView{id:mixScroll;anchors.fill:parent;clip:true;contentWidth:availableWidth;ScrollBar.vertical:SolidBar{policy:ScrollBar.AsNeeded}
        ColumnLayout{width:mixScroll.availableWidth-(contentStack.width<640?36:(contentStack.width<880?44:68));x:contentStack.width<640?18:(contentStack.width<880?22:34);spacing:20
         Item{Layout.preferredHeight:12}
         RowLayout{Layout.fillWidth:true;spacing:18
          IconButton{objectName:"mixBackButton";iconSource:"icons/back.svg";iconSize:20;implicitWidth:44;implicitHeight:44;ToolTip.visible:hovered;ToolTip.text:qsTr("Volver");onClicked:musicbox.closeMix()}
          RoundedArtwork{Layout.preferredWidth:150;Layout.preferredHeight:150;radius:16;clip:true
           gradient:Gradient{orientation:Gradient.Vertical;GradientStop{position:0;color:Qt.darker(w.accent,1.6)}GradientStop{position:1;color:w.card}}
           Grid{anchors.fill:parent;columns:mixPage.mixCovers.length>=4?2:1
            Repeater{model:mixPage.mixCovers;delegate:Image{required property string modelData;width:mixPage.mixCovers.length>=4?75:150;height:width;source:modelData;sourceSize.width:width*2;sourceSize.height:height*2;fillMode:Image.PreserveAspectCrop;asynchronous:true}}}
           Icon{anchors.centerIn:parent;visible:mixPage.mixCovers.length===0;source:"icons/playlist.svg";size:42}}
          ColumnLayout{Layout.fillWidth:true;spacing:4
           Label{visible:musicbox.mixEyebrow.length>0;text:musicbox.mixEyebrow.toUpperCase();color:w.accent;font.pixelSize:11;font.bold:true;font.letterSpacing:1.2}
           Label{objectName:"mixPageTitle";Layout.fillWidth:true;text:musicbox.mixTitle;color:w.fg;font.pixelSize:28;font.bold:true;wrapMode:Text.WordWrap;maximumLineCount:2;elide:Text.ElideRight}
           Label{objectName:"mixPageMeta";Layout.fillWidth:true;text:mixPage.mixMeta;color:w.muted;font.pixelSize:13;wrapMode:Text.WordWrap}
           Flow{Layout.fillWidth:true;Layout.topMargin:8;spacing:10
            CenterButton{objectName:"mixPlayButton";visible:musicbox.mixTracks.length>0;implicitWidth:150;text:qsTr("Reproducir");highlighted:true;onClicked:musicbox.playHomeMixFrom(musicbox.mixKey,0,false);background:Rectangle{radius:22;color:parent.down?Mb.Theme.accentPressed:(parent.hovered?Mb.Theme.accentHover:w.accent);Behavior on color{ColorAnimation{duration:110}}}}
            CenterButton{objectName:"mixShuffleButton";visible:musicbox.mixTracks.length>1;implicitWidth:140;text:qsTr("Aleatorio");onClicked:musicbox.playHomeMixFrom(musicbox.mixKey,0,true);background:Rectangle{radius:22;color:parent.hovered?(musicbox.darkMode?Mb.Theme.adaptiveColor("#292B31"):Mb.Theme.adaptiveColor("#E7EDF5")):w.card;border.width:1;border.color:w.line}}
            CenterButton{objectName:"mixSaveButton";visible:musicbox.mixCanSave&&musicbox.mixTracks.length>0;enabled:!musicbox.mixSaved;implicitWidth:200;text:musicbox.mixSaved?qsTr("Guardada como playlist"):qsTr("Guardar como playlist");onClicked:musicbox.saveHomeMixAsPlaylist(musicbox.mixKey);background:Rectangle{radius:22;color:parent.hovered&&parent.enabled?(musicbox.darkMode?Mb.Theme.adaptiveColor("#292B31"):Mb.Theme.adaptiveColor("#E7EDF5")):w.card;border.width:1;border.color:w.line}}}}}
         ColumnLayout{Layout.fillWidth:true;spacing:10;Repeater{model:musicbox.mixTracks;delegate:RowItem{Layout.fillWidth:true;itemData:modelData;web:!modelData.path;mixKey:musicbox.mixKey;mixIndex:index}}}
         Item{Layout.preferredHeight:30}}}}
    }
    Item{id:libraryViewport;clip:true
     Item{id:libraryPage;anchors.fill:parent
     ColumnLayout{anchors.fill:parent;anchors.margins:20;anchors.bottomMargin:8;spacing:12
      RowLayout{Layout.fillWidth:true;spacing:8
       IconButton{visible:w.collectionKind()!=="";iconSource:"icons/previous.svg";iconSize:16;Accessible.name:qsTr("Volver");ToolTip.visible:hovered;ToolTip.text:qsTr("Volver");onClicked:w.closeLibraryCollection()}
       ColumnLayout{Layout.maximumWidth:Math.max(120,contentStack.width-260);spacing:1
        Label{objectName:"libraryContextLabel";visible:w.collectionKind()!=="";text:w.collectionKind()==="playlist"?qsTr("PLAYLIST"):qsTr("CARPETA");color:w.accent;font.pixelSize:10;font.bold:true;font.letterSpacing:1.4}
        Heading{objectName:"libraryHeading";Layout.fillWidth:true;text:w.collectionName()||(w.libraryFilter==="playlists"?"Playlists":(w.libraryFilter==="folders"?qsTr("Carpetas"):qsTr("Mi música")));elide:Text.ElideRight}
        Label{objectName:"libraryCollectionCount";visible:w.collectionKind()!=="";readonly property int totalPlays:{var s=0;var arr=musicbox.library||[];for(var i=0;i<arr.length;i++)s+=(arr[i].clicks||0);return s}text:musicbox.library.length+(musicbox.library.length===1?qsTr(" canción"):qsTr(" canciones"))+(totalPlays>0?"  ·  🎧 "+totalPlays:"");color:w.muted;font.pixelSize:11}
       }
       Item{Layout.fillWidth:true}
       IconButton{objectName:"previousCollectionButton";visible:w.collectionKind()!=="";enabled:w.adjacentCollection(-1)!=="";iconSource:"icons/prev_page.svg";iconSize:16;Accessible.name:w.collectionKind()==="playlist"?qsTr("Playlist anterior"):qsTr("Carpeta anterior");ToolTip.visible:hovered;ToolTip.text:Accessible.name;onClicked:w.navigateAdjacentCollection(-1)}
       IconButton{objectName:"nextCollectionButton";visible:w.collectionKind()!=="";enabled:w.adjacentCollection(1)!=="";iconSource:"icons/next_page.svg";iconSize:16;Accessible.name:w.collectionKind()==="playlist"?qsTr("Playlist siguiente"):qsTr("Carpeta siguiente");ToolTip.visible:hovered;ToolTip.text:Accessible.name;onClicked:w.navigateAdjacentCollection(1)}
       IconButton {
        id: openPlaylistMore
        visible: w.libraryPlaylist !== ""
        iconSource: "icons/more.svg"
        iconSize: 16
        Accessible.name: qsTr("Opciones de playlist")
        ToolTip.visible: hovered
        ToolTip.text: Accessible.name
        onClicked: playlistActionsMenu.openFor(openPlaylistMore, w.libraryPlaylist)
       }
       IconButton{id:libraryMoreButton;objectName:"libraryMoreButton";visible:w.libraryPlaylist==="";iconSource:"icons/more.svg";iconSize:16;Accessible.name:qsTr("Más opciones");ToolTip.visible:hovered;ToolTip.text:qsTr("Más opciones");onClicked:libraryActionsMenu.popup(libraryMoreButton,0,libraryMoreButton.height+4)}
       IconButton{visible:w.libraryPlaylist==="";iconSource:"icons/plus.svg";iconSize:17;ToolTip.visible:hovered;ToolTip.text:qsTr("Nueva playlist");onClicked:newPlaylistDialog.open()}
       IconButton{objectName:"locateCurrentSongButton";visible:Object.keys(musicbox.currentTrack).length>0;iconSource:"icons/locate.svg";iconSize:17;ToolTip.visible:hovered;ToolTip.text:qsTr("Ir a la canción actual");onClicked:w.locateCurrentSong()}
       IconButton{iconSource:"icons/shuffle.svg";iconSize:17;ToolTip.visible:hovered;ToolTip.text:qsTr("Reproducir visible en aleatorio");onClicked:musicbox.shuffleVisible()}
       IconButton{iconSource:"icons/refresh.svg";iconSize:16;busy:musicbox.libraryRefreshing;enabled:!busy;ToolTip.visible:hovered;ToolTip.text:qsTr("Actualizar biblioteca");onClicked:musicbox.refreshLibrary()}
      }
      Item {
       id:staticLibraryTools
       visible:w.collectionKind()===""
       Layout.fillWidth:true
       Layout.preferredHeight:controlsContent.implicitHeight
      }
      ColumnLayout {
       id:controlsContent
       objectName:"collectionControls"
       parent:w.collectionKind()!==""?collectionOverlay:staticLibraryTools
       width:parent.width
       spacing:8
      Rectangle{objectName:"librarySearchCard";Layout.fillWidth:true;height:60;radius:16;color:w.card;border.width:1;border.color:librarySearch.activeFocus?w.accent:"transparent";Behavior on border.color{ColorAnimation{duration:140}}RowLayout{anchors.fill:parent;anchors.leftMargin:12;anchors.rightMargin:7;spacing:8;Icon{source:"icons/search.svg";size:18}CenterField{id:librarySearch;embedded:true;Layout.fillWidth:true;placeholderText:qsTr("Buscar en tu música");onTextChanged:if(!w.synchronizingLibrarySearch)musicbox.setLibraryQuery(text)}IconButton{visible:librarySearch.text.length;iconSource:"icons/close.svg";iconSize:16;onClicked:librarySearch.clear()}}}
      RowLayout{Layout.fillWidth:true;spacing:8;Chip{text:qsTr("Canciones");value:"songs"}Chip{text:"Playlists";value:"playlists"}Chip{text:qsTr("Carpetas");value:"folders"}Item{Layout.fillWidth:true}Item{id:sortPill;objectName:"librarySortButton";readonly property bool compactSort:contentStack.width<480;visible:!(w.libraryFilter==="playlists"&&w.libraryPlaylist==="")&&!(w.libraryFilter==="folders"&&w.libraryFolder===""&&w.libraryPlaylist==="");Layout.preferredWidth:compactSort?36:(sortRow.implicitWidth+26);Layout.preferredHeight:36;Accessible.role:Accessible.Button;Accessible.name:qsTr("Ordenar");ToolTip.visible:sortMouse.containsMouse&&compactSort;ToolTip.text:w.sortLabel(musicbox.librarySort,musicbox.librarySortAscending);Rectangle{anchors.fill:parent;radius:18;color:sortMouse.containsMouse?Mb.Theme.cardHover:w.card;border.width:1;border.color:w.line;Behavior on color{ColorAnimation{duration:120}}}RowLayout{id:sortRow;anchors.centerIn:parent;spacing:6;Icon{source:"icons/sort.svg";size:15}Label{visible:!sortPill.compactSort;text:w.sortLabel(musicbox.librarySort,musicbox.librarySortAscending);color:sortMouse.containsMouse?w.fg:w.muted;font.pixelSize:12;font.bold:true}}MouseArea{id:sortMouse;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:sortMenu.popup(sortPill,0,sortPill.height+4)}Menu{id:sortMenu;background:Rectangle{implicitWidth:220;radius:14;color:w.panel;border.width:1;border.color:w.line}Repeater{model:w.sortModes;MenuItem{readonly property bool current:modelData===musicbox.librarySort;text:(current?"✓  ":"      ")+w.sortLabel(modelData,current?musicbox.librarySortAscending:true);onTriggered:musicbox.setLibrarySort(modelData,current?!musicbox.librarySortAscending:true)}}}}Label{visible:contentStack.width>=540;text:w.libraryFilter==="playlists"&&w.libraryPlaylist===""?(musicbox.playlists.length+(musicbox.playlists.length===1?qsTr(" playlist"):qsTr(" playlists"))):(w.libraryFilter==="folders"&&w.libraryFolder===""&&w.libraryPlaylist===""?(musicbox.folders.length+(musicbox.folders.length===1?qsTr(" carpeta"):qsTr(" carpetas"))):(musicbox.library.length+(musicbox.library.length===1?qsTr(" canción"):qsTr(" canciones"))));color:w.muted;font.pixelSize:12}}
      RowLayout {
       objectName:"playlistTools"
       Layout.fillWidth:true
       visible:w.libraryPlaylist!==""
       spacing:6
       Mb.ArtistFilter {
        objectName:"playlistArtistFilter"
        Layout.maximumWidth:Math.min(260,Math.max(130,contentStack.width-120))
        artists:musicbox.libraryArtists
        selectedArtist:musicbox.libraryArtist
        artistPhotos:musicbox.artistPhotos
        onPhotoRequested:function(artist){musicbox.requestArtistPhoto(artist)}
        onArtistSelected:function(artist){musicbox.setLibraryArtist(artist)}
       }
       IconButton {
        objectName:"clearPlaylistArtistFilter"
        visible:musicbox.libraryArtist!==""
        iconSource:"icons/close.svg"
        iconSize:14
        iconColor:w.accent
        Accessible.name:qsTr("Quitar filtro de artista")
        ToolTip.visible:hovered
        ToolTip.text:qsTr("Quitar filtro de artista")
        onClicked:musicbox.setLibraryArtist("")
       }
       Item{Layout.fillWidth:true}
       AutoDownloadPill{objectName:"playlistAutoDownload";compact:contentStack.width<480;section:w.libraryPlaylist!==""?("playlist:"+w.libraryPlaylist):""}
      }
      Mb.PlaylistSuggestions {
       objectName:"playlistSuggestions"
       Layout.fillWidth:true
       Layout.preferredHeight:implicitHeight
       Layout.maximumHeight:implicitHeight
       Layout.topMargin:visible?2:-8
       enabled:visible
       // Solo con una playlist abierta, sin búsqueda ni filtro de artista que cambien lo que ves.
       readonly property bool wanted:w.libraryPlaylist!==""&&musicbox.playlistSuggestionsPlaylist===w.libraryPlaylist&&librarySearch.text.length===0&&musicbox.libraryArtist===""
       suggestions:wanted?musicbox.playlistSuggestions:[]
       loading:wanted&&musicbox.playlistSuggestionsLoading
       collapsed:musicbox.playlistSuggestionsCollapsed
       onPlayRequested:function(track){musicbox.playOnline(track)}
       onAddRequested:function(track){musicbox.addSuggestionToPlaylist(track)}
       onRefreshRequested:musicbox.loadPlaylistSuggestions(w.libraryPlaylist,true)
       onCollapseToggled:function(value){musicbox.setPlaylistSuggestionsCollapsed(value)}
      }
      }
      ColumnLayout{Layout.fillWidth:true;Layout.fillHeight:true;visible:w.libraryFilter==="folders"&&w.libraryFolder===""&&w.libraryPlaylist==="";spacing:8;Label{Layout.fillWidth:true;Layout.topMargin:40;visible:musicbox.folders.length===0;horizontalAlignment:Text.AlignHCenter;wrapMode:Text.WordWrap;text:qsTr("No hay carpetas todavía. Agrega una carpeta de música en Configuración.");color:w.muted}Item{Layout.fillWidth:true;Layout.fillHeight:true;visible:musicbox.folders.length===0}GridView{id:foldersGrid;readonly property int cols:Math.max(1,Math.floor(Math.max(1,width)/172));visible:musicbox.folders.length>0;Layout.fillWidth:true;Layout.fillHeight:true;cellWidth:Math.floor(Math.max(172,width)/cols);cellHeight:210;clip:true;model:musicbox.folders;delegate:Rectangle{width:Math.max(140,foldersGrid.cellWidth-14);height:196;radius:18;color:folderMouse.containsMouse?(musicbox.darkMode?Mb.Theme.adaptiveColor("#292B31"):Mb.Theme.adaptiveColor("#E7EDF5")):w.card;border.width:w.libraryFolder===modelData.name?1:0;border.color:w.accent;ColumnLayout{anchors.fill:parent;anchors.margins:12;spacing:8;RoundedArtwork{Layout.fillWidth:true;Layout.preferredHeight:116;radius:12;color:Mb.Theme.adaptiveColor("#283140");clip:true;Image{id:folderCover;anchors.fill:parent;source:modelData.thumbnail||"";fillMode:Image.PreserveAspectCrop;asynchronous:true}Shimmer{anchors.fill:parent;cornerRadius:11;visible:folderCover.status===Image.Loading}Icon{anchors.centerIn:parent;visible:!modelData.thumbnail;source:"icons/music.svg";size:20}}ColumnLayout{Layout.fillWidth:true;Label{Layout.fillWidth:true;text:modelData.name;color:w.fg;font.bold:true;elide:Text.ElideRight}Label{text:modelData.subtitle+(modelData.clicks>0?"  ·  🎧 "+modelData.clicks:"");color:w.muted;font.pixelSize:11}}}MouseArea{id:folderMouse;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:w.openLibraryCollection("folder",modelData.name)}}}}
      GridView{id:playlistsGrid;objectName:"playlistsGrid";readonly property int cols:Math.max(1,Math.floor(Math.max(1,width)/172));property int dragTarget:-1;visible:w.libraryFilter==="playlists"&&w.libraryPlaylist==="";Layout.fillWidth:true;Layout.fillHeight:true;cellWidth:Math.floor(Math.max(172,width)/cols);cellHeight:210;clip:true;model:musicbox.visiblePlaylists;delegate:Item{id:playlistSlot;width:Math.max(140,playlistsGrid.cellWidth-14);height:196;z:plHover.held?10:0;Rectangle{id:playlistCard;width:parent.width;height:196;radius:18;color:plHover.containsMouse?(musicbox.darkMode?Mb.Theme.adaptiveColor("#25282E"):Mb.Theme.adaptiveColor("#E7EDF5")):w.card;border.width:playlistsGrid.dragTarget===index?1:0;border.color:playlistsGrid.dragTarget===index?w.accent:(musicbox.darkMode?Mb.Theme.adaptiveColor("#2C2F36"):Mb.Theme.adaptiveColor("#D5DCE6"));ToolTip.visible:plHover.containsMouse&&!plHover.held;ToolTip.delay:900;ToolTip.text:qsTr("Mantén pulsado y arrastra para ordenar");ColumnLayout{anchors.fill:parent;anchors.margins:12;spacing:8;RoundedArtwork{Layout.fillWidth:true;Layout.preferredHeight:116;radius:12;color:Mb.Theme.adaptiveColor("#242A35");clip:true;Image{id:playlistCover;anchors.fill:parent;source:modelData.thumbnail||"";fillMode:Image.PreserveAspectCrop;asynchronous:true}Shimmer{anchors.fill:parent;cornerRadius:12;visible:playlistCover.status===Image.Loading}Icon{anchors.centerIn:parent;visible:!modelData.thumbnail;source:"icons/playlist.svg";size:34}}RowLayout{Layout.fillWidth:true;ColumnLayout{Layout.fillWidth:true;Label{Layout.fillWidth:true;text:modelData.name;color:w.fg;font.bold:true;font.pixelSize:13;elide:Text.ElideRight}Label{Layout.fillWidth:true;text:(modelData.description||modelData.subtitle)+(modelData.clicks>0?"  ·  🎧 "+modelData.clicks:"");color:w.muted;font.pixelSize:11;elide:Text.ElideRight}}IconButton{id:playlistCardMore;iconSource:"icons/more.svg";iconSize:16;Accessible.name:qsTr("Opciones de playlist");ToolTip.visible:hovered;ToolTip.text:Accessible.name;onClicked:playlistActionsMenu.openFor(playlistCardMore,modelData.name)}}}MouseArea{id:plHover;objectName:"playlistDragArea";property string playlistName:modelData.name;property bool held:false;property bool suppressClick:false;anchors.fill:parent;anchors.rightMargin:36;hoverEnabled:true;cursorShape:held?Qt.ClosedHandCursor:Qt.PointingHandCursor;preventStealing:held;drag.target:held?playlistCard:null;drag.axis:Drag.XAndYAxis;onPressed:suppressClick=false;onPressAndHold:{held=true;suppressClick=true}onPositionChanged:function(mouse){if(held){var point=mapToItem(playlistsGrid.contentItem,mouse.x,mouse.y);playlistsGrid.dragTarget=playlistsGrid.indexAt(point.x,point.y)}}onReleased:{var moved=held;var destination=playlistsGrid.dragTarget;var sourceName=modelData.name;var targetName=destination>=0&&destination<musicbox.visiblePlaylists.length?musicbox.visiblePlaylists[destination].name:"";held=false;playlistCard.x=0;playlistCard.y=0;playlistsGrid.dragTarget=-1;if(moved&&targetName!==""&&sourceName!==targetName)Qt.callLater(function(){musicbox.movePlaylist(sourceName,targetName)})}onCanceled:{held=false;playlistCard.x=0;playlistCard.y=0;playlistsGrid.dragTarget=-1}onClicked:if(!suppressClick)w.openLibraryCollection("playlist",modelData.name)}}}ScrollBar.vertical:SolidBar{}Empty{visible:parent.count===0;emptyTitle:qsTr("No hay playlists todavía");detailText:qsTr("Crea una con el botón + o agrega canciones desde cualquier vista")}}
      ListView{id:libraryList;objectName:"libraryList"
       property real headerOffset:0
       property real previousY:0
       property real lastDelta:0
       property bool settlingHeader:false
       function resetHeader(){
        headerSettleTimer.stop()
        settlingHeader=false
        positionViewAtBeginning()
        previousY=contentY
        headerOffset=0
       }
       onContentYChanged:{
        var delta=contentY-previousY
        previousY=contentY
        if(w.collectionKind()===""){headerOffset=0;return}
        var maxHide=collectionOverlay.height
        var naturalY=originY-contentY
        if(contentY<=originY||librarySearch.activeFocus||sortMenu.opened){
         headerSettleTimer.stop()
         settlingHeader=false
         headerOffset=0
         return
        }
        if(Math.abs(delta)<0.05)return
        lastDelta=delta
        settlingHeader=false
        headerOffset=Math.max(-maxHide,Math.min(0,Math.max(headerOffset-delta,naturalY)))
        headerSettleTimer.restart()
       }
       Timer{
        id:headerSettleTimer
        interval:140
        onTriggered:{
         var maxHide=collectionOverlay.height
         var naturalY=libraryList.originY-libraryList.contentY
         if(w.collectionKind()===""||libraryList.contentY<=libraryList.originY||librarySearch.activeFocus||sortMenu.opened)return
         if(libraryList.headerOffset<0&&libraryList.headerOffset>-maxHide&&naturalY<-maxHide){
          libraryList.settlingHeader=true
          libraryList.headerOffset=libraryList.lastDelta<0?0:-maxHide
         }
        }
       }
       Rectangle{
        id:collectionOverlay
        visible:w.collectionKind()!==""
        width:libraryList.width
        height:controlsContent.implicitHeight+12
        y:libraryList.headerOffset
        z:3
        color:w.color
        Behavior on y{enabled:libraryList.settlingHeader;NumberAnimation{duration:140;easing.type:Easing.OutCubic}}
       }
       activeFocusOnTab:true
       keyNavigationEnabled:true
       header:Item{
        width:libraryList.width
        height:w.collectionKind()===""?0:controlsContent.implicitHeight+12
       }
       visible:(w.libraryFilter!=="playlists"&&!(w.libraryFilter==="folders"&&w.libraryFolder===""))||w.libraryPlaylist!=="";Layout.fillWidth:true;Layout.fillHeight:true;rightMargin:4;model:musicbox.library;spacing:8;clip:true;delegate:RowItem{itemData:modelData;libraryRow:true}add:Transition{NumberAnimation{properties:"opacity,scale";from:.7;to:1;duration:180;easing.type:Easing.OutCubic}}remove:Transition{NumberAnimation{property:"opacity";to:0;duration:100}}move:Transition{NumberAnimation{properties:"x,y";duration:190;easing.type:Easing.OutCubic}}displaced:Transition{NumberAnimation{properties:"x,y";duration:190;easing.type:Easing.OutCubic}}ScrollBar.vertical:SolidBar{}Empty{objectName:"libraryEmptyState";visible:parent.count===0;emptyTitle:librarySearch.text.length>0||musicbox.libraryArtist!==""?qsTr("Sin canciones con estos filtros"):(w.libraryPlaylist==="Favoritos"?qsTr("Tus favoritas, en un solo lugar"):(w.libraryPlaylist!==""?qsTr("Playlist vacía"):qsTr("No hay canciones aquí")));detailText:librarySearch.text.length>0||musicbox.libraryArtist!==""?qsTr("Cambia el artista o la búsqueda"):(w.libraryPlaylist==="Favoritos"?qsTr("Marca canciones con el corazón para guardarlas aquí"):(w.libraryPlaylist!==""?qsTr("Agrega canciones a esta playlist desde el menú de 3 puntos"):qsTr("Prueba otra búsqueda o carpeta")))}}
     }}
     DragHandler {
      id:collectionDrag
      target:null
      enabled:w.collectionKind()!==""&&!w.collectionAnimating
      acceptedButtons:Qt.LeftButton
      xAxis.enabled:true
      yAxis.enabled:false
      grabPermissions:PointerHandler.CanTakeOverFromItems|PointerHandler.ApprovesTakeOverByAnything
      onActiveTranslationChanged:{
       if(!active)return
       var distance=activeTranslation.x
       var direction=distance<0?1:-1
       var resisted=w.adjacentCollection(direction)===""?distance*.18:distance
       libraryPage.x=resisted
       libraryPage.opacity=Math.max(.72,1-Math.abs(resisted)/Math.max(1,libraryViewport.width)*.36)
      }
      onActiveChanged:{
       if(active)return
       var distance=activeTranslation.x
       var direction=distance<0?1:-1
       if(Math.abs(distance)>libraryViewport.width*.16&&w.adjacentCollection(direction)!=="")
        w.navigateAdjacentCollection(direction)
       else
        collectionSnapBack.start()
      }
     }
     ParallelAnimation {
      id:collectionSnapBack
      NumberAnimation{target:libraryPage;property:"x";to:0;duration:210;easing.type:Easing.OutCubic}
      NumberAnimation{target:libraryPage;property:"opacity";to:1;duration:170}
     }
     SequentialAnimation {
      id:collectionSlide
      onStarted:w.collectionAnimating=true
      onStopped:{w.collectionAnimating=false;libraryPage.x=0;libraryPage.opacity=1}
      ParallelAnimation {
       NumberAnimation{target:libraryPage;property:"x";to:-w.pendingCollectionDirection*libraryViewport.width;duration:185;easing.type:Easing.InCubic}
       NumberAnimation{target:libraryPage;property:"opacity";to:.28;duration:155}
      }
      ScriptAction{script:{w.openLibraryCollection(w.pendingCollectionKind,w.pendingCollectionName);libraryPage.x=w.pendingCollectionDirection*libraryViewport.width*.3;libraryPage.opacity=.35}}
      ParallelAnimation {
       NumberAnimation{target:libraryPage;property:"x";to:0;duration:245;easing.type:Easing.OutCubic}
       NumberAnimation{target:libraryPage;property:"opacity";to:1;duration:190}
      }
     }
    }
    Dl.DownloadsPage{id:downloadsPage}
    Item{ColumnLayout{anchors.fill:parent;anchors.margins:contentStack.width<640?18:(contentStack.width<880?22:34);spacing:16;Heading{text:qsTr("Historial")}Mb.Card{Layout.fillWidth:true;Layout.fillHeight:true;Dl.HistoryPanel{anchors.fill:parent;anchors.margins:contentStack.width<520?10:16;Component.onCompleted:downloads.historyRefresh()}}}}
   }


  }}
 }
 Rectangle {
    id:bottomPlayer;objectName:"bottomPlayer"
    visible:(Object.keys(musicbox.currentTrack).length>0||musicbox.connectRemoteActive)&&!w.sideLayout
    opacity:visible?1:0;Behavior on opacity{NumberAnimation{duration:180;easing.type:Easing.OutCubic}}
    Layout.fillWidth:true;Layout.preferredHeight:96;color:w.panel
    RowLayout{anchors.fill:parent;anchors.margins:12;spacing:16
     RowLayout{id:playerLeftCluster;readonly property real fixedWidth:Math.round(Math.min(300,w.width*.24));Layout.preferredWidth:fixedWidth;Layout.minimumWidth:fixedWidth;Layout.maximumWidth:fixedWidth;Layout.alignment:Qt.AlignVCenter;spacing:10
      RoundedArtwork{Layout.preferredWidth:52;Layout.preferredHeight:52;color:w.card;radius:8;clip:true
       Image{anchors.fill:parent;source:musicbox.currentTrack.thumbnail||"";asynchronous:true;fillMode:Image.PreserveAspectCrop}
       Mb.AnimatedArtwork{anchors.fill:parent;visible:w.active&&!musicbox.videoMode&&!musicbox.connectRemoteActive;track:musicbox.currentTrack}
      }
      ColumnLayout{Layout.fillWidth:true;spacing:3
       MarqueeLabel{objectName:"playerTitleMarquee";Layout.fillWidth:true;text:musicbox.currentTrack.title||"";color:w.fg;font.bold:true;font.pixelSize:14}
       MarqueeLabel{objectName:"playerArtistMarquee";Layout.fillWidth:true;text:musicbox.currentTrack.artist||"";color:w.muted;font.pixelSize:12}
      }
      PlayerButton{iconSource:musicbox.currentFavorite?"icons/heart_filled.svg":"icons/heart.svg";iconColor:musicbox.currentFavorite?w.accent:w.muted;onClicked:musicbox.toggleFavorite()}
     }
     ColumnLayout{Layout.fillWidth:true;Layout.fillHeight:true;Layout.alignment:Qt.AlignVCenter;spacing:0
      RowLayout{Layout.alignment:Qt.AlignHCenter;spacing:4
       PlayerButton{iconSource:"icons/shuffle.svg";iconColor:musicbox.shuffleOn?w.accent:w.muted;ToolTip.visible:hovered;ToolTip.text:qsTr("Aleatorio");onClicked:musicbox.toggleShuffle()}
       PlayerButton{iconSource:"icons/previous.svg";onClicked:musicbox.skip(-1)}
       PlayerButton{objectName:"playerPlayButton";implicitWidth:44;implicitHeight:44;busy:musicbox.playerLoading;enabled:!busy;iconColor:w.panel;iconSource:musicbox.playing?"icons/pause.svg":"icons/play.svg";onClicked:musicbox.togglePlayback();background:Rectangle{radius:22;color:w.fg}}
       PlayerButton{iconSource:"icons/next.svg";onClicked:musicbox.skip(1)}
       PlayerButton{iconSource:musicbox.repeatMode===2?"icons/repeat_one.svg":"icons/repeat.svg";iconColor:musicbox.repeatMode?w.accent:w.muted;ToolTip.visible:hovered;ToolTip.text:qsTr("Repetición");onClicked:musicbox.cycleRepeat()}
      }
      RowLayout{Layout.fillWidth:true;spacing:8
       Label{text:w.clock(musicbox.playerPosition);color:w.muted;font.pixelSize:10}
       PlayerSlider{waveBar:true;fillGradient:true;Layout.fillWidth:true;from:0;to:Math.max(1,musicbox.playerDuration);value:musicbox.playerPosition;onMoved:musicbox.seek(value)}
       Label{text:w.clock(musicbox.playerDuration);color:w.muted;font.pixelSize:10}
      }
     }
     RowLayout{spacing:2
      PlayerButton{objectName:"videoToggle";visible:musicbox.videoAvailable&&!musicbox.connectRemoteActive;iconSource:"icons/video.svg";iconColor:musicbox.videoMode?w.accent:w.muted;onClicked:{if(!musicbox.videoMode)w.expanded=true;musicbox.setVideoMode(!musicbox.videoMode)}}
      PlayerButton{objectName:"lyricsToggle";visible:musicbox.lyrics.available;iconSource:"icons/lyrics.svg";iconColor:lyricsDrawer.opened?w.accent:w.muted;onClicked:musicbox.lyrics.toggle()}
      PlayerButton{iconSource:"icons/queue.svg";ToolTip.visible:hovered;ToolTip.text:qsTr("Cola");onClicked:queueDrawer.open()}
      Item{
       implicitWidth:36;implicitHeight:36
       PlayerButton{id:connectButton;objectName:"connectButton";anchors.fill:parent;iconSource:musicbox.connectDeviceIcon;iconColor:musicbox.connectRemoteActive?w.accent:(musicbox.connectOtherCount>0?w.fg:w.muted);ToolTip.visible:hovered;ToolTip.text:musicbox.connectRemoteActive?(qsTr("Escuchando en ")+musicbox.connectDeviceName):qsTr("Dispositivos");onClicked:connectPopup.visible?connectPopup.close():connectPopup.open()}
       Rectangle{visible:musicbox.connectRemoteActive||musicbox.connectOtherCount>0;width:7;height:7;radius:4;color:w.accent;anchors.right:parent.right;anchors.top:parent.top;anchors.rightMargin:5;anchors.topMargin:5;border.width:1;border.color:w.panel}
      }
      PlayerButton{id:playerMoreButton;objectName:"playerMoreButton";iconSource:"icons/more.svg";onClicked:playerTrackMenu.popup(playerMoreButton,0,-playerTrackMenu.implicitHeight)}
      PlayerButton{iconSource:musicbox.muted||musicbox.volume===0?"icons/volume_muted.svg":"icons/volume.svg";onClicked:musicbox.toggleMute()}
      PlayerSlider{Layout.preferredWidth:w.width<1000?60:85;from:0;to:1;value:musicbox.volume;onMoved:musicbox.setVolume(value)}
      PlayerButton{objectName:"expandPlayerButton";iconSource:"icons/expand.svg";ToolTip.visible:hovered;ToolTip.text:qsTr("Ampliar reproductor");onClicked:w.expanded=true}
     }
    }
    Menu{id:playerTrackMenu;margins:12;ActionItem{objectName:'crossfadeQuickToggle'; text: qsTr('Crossfade');iconSource: 'icons/shuffle.svg';checkable:true;checked:musicbox.crossfadeSeconds>0;onTriggered:musicbox.setCrossfadeEnabled(checked)}background:Rectangle{implicitWidth:278;radius:14;color:w.panel;border.width:1;border.color:w.line}ActionItem{text:musicbox.playing?qsTr("Pausar"):qsTr("Reproducir");iconSource:musicbox.playing?"icons/pause.svg":"icons/play.svg";onTriggered:musicbox.togglePlayback()}ActionItem{visible:musicbox.lyrics.available;text:lyricsDrawer.opened?qsTr("Ocultar letra"):qsTr("Ver letra");iconSource:"icons/lyrics.svg";onTriggered:musicbox.lyrics.toggle()}ActionItem{text:qsTr("Reproducir a continuación");iconSource:"icons/next.svg";onTriggered:musicbox.playNextTrack(musicbox.currentTrack)}ActionItem{text:qsTr("Agregar a la cola");iconSource:"icons/queue.svg";onTriggered:musicbox.addToQueue(musicbox.currentTrack)}MenuSeparator{}ActionItem{text:musicbox.currentFavorite?qsTr("Quitar de favoritas"):qsTr("Agregar a favoritas");iconSource:musicbox.currentFavorite?"icons/heart_filled.svg":"icons/heart.svg";onTriggered:musicbox.toggleFavorite()}ActionItem{text:qsTr("Agregar a playlist");iconSource:"icons/playlist.svg";onTriggered:{addToPlaylistDialog.openFor(musicbox.currentTrack)}}MenuSeparator{}ActionItem{text:qsTr("Canciones similares");iconSource:"icons/music.svg";onTriggered:relatedDialog.openFor(musicbox.currentTrack)}ActionItem{text:qsTr("Ver alternativas");iconSource:"icons/sparkle.svg";onTriggered:alternativesDialog.openFor(musicbox.currentTrack)}ActionItem{text:qsTr("Información de la canción");iconSource:"icons/info.svg";onTriggered:trackInfoDialog.openFor(musicbox.currentTrack)}ActionItem{visible:!!musicbox.currentTrack.path;height:visible?implicitHeight:0;text:qsTr("Mostrar en carpeta");iconSource:"icons/folder.svg";onTriggered:musicbox.showInFolder(musicbox.currentTrack.path)}MenuSeparator{visible:!!musicbox.currentTrack.path;height:visible?implicitHeight:0}ActionItem{visible:!!musicbox.currentTrack.path;height:visible?implicitHeight:0;text:qsTr("Eliminar del dispositivo");iconSource:"icons/trash.svg";critical:true;onTriggered:{deleteTrackDialog.targetTrack=musicbox.currentTrack;deleteTrackDialog.open()}}}
   }
 }

 Rectangle{id:sidePlayer;objectName:"sidePlayer";visible:w.sidePlayerVisible;anchors.top:parent.top;anchors.bottom:parent.bottom;anchors.right:parent.right;anchors.rightMargin:w.sideDrawerWidth;width:w.effectiveSidePlayerWidth;color:w.color;readonly property var upcoming:musicbox.sideUpcoming||[];opacity:visible?1:0
  Behavior on opacity{NumberAnimation{duration:180;easing.type:Easing.OutCubic}}
  Behavior on anchors.rightMargin{enabled:w.sidePlayerDragWidth<0;NumberAnimation{duration:220;easing.type:Easing.OutCubic}}
  Behavior on width{enabled:w.sidePlayerDragWidth<0;NumberAnimation{duration:220;easing.type:Easing.OutCubic}}
  Rectangle{anchors.top:parent.top;anchors.bottom:parent.bottom;anchors.left:parent.left;width:1;color:w.line;opacity:0.65}
  Item{id:sidePlayerResizer;objectName:"sidePlayerResizer";anchors.top:parent.top;anchors.bottom:parent.bottom;anchors.left:parent.left;width:10;z:30
   Rectangle{anchors.top:parent.top;anchors.bottom:parent.bottom;anchors.left:parent.left;width:3;color:w.accent;opacity:(resizerMouse.containsMouse||resizerMouse.pressed)?0.9:0;Behavior on opacity{NumberAnimation{duration:130}}}
   MouseArea{id:resizerMouse;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.SplitHCursor;preventStealing:true
    ToolTip.visible:containsMouse&&!pressed;ToolTip.delay:600;ToolTip.text:qsTr("Arrastra para ajustar el ancho (doble clic para restablecer)")
    onPressed:w.sidePlayerDragWidth=sidePlayer.width
    onPositionChanged:function(mouse){if(!pressed)return;var gx=mapToItem(w.contentItem,mouse.x,0).x;var raw=Math.round(w.width-w.sideDrawerWidth-gx);w.sidePlayerDragWidth=Math.max(w.sidePlayerMinWidth,Math.min(w.sidePlayerMaxWidth,raw))}
    onReleased:{if(w.sidePlayerDragWidth>0)musicbox.setSidePlayerWidth(w.sidePlayerDragWidth);w.sidePlayerDragWidth=-1}
    onCanceled:w.sidePlayerDragWidth=-1
    onDoubleClicked:{w.sidePlayerDragWidth=-1;musicbox.setSidePlayerWidth(0)}
   }
  }
  ColumnLayout{anchors.fill:parent;anchors.leftMargin:20;anchors.rightMargin:18;anchors.topMargin:20;anchors.bottomMargin:16;spacing:12
   ColumnLayout{Layout.fillWidth:true;spacing:12
    RoundedArtwork{id:sideArt;readonly property real artSize:Math.max(164,Math.min(380,sidePlayer.width-56,w.height*0.36));Layout.alignment:Qt.AlignHCenter;Layout.preferredWidth:artSize;Layout.preferredHeight:artSize;color:w.card;radius:16;clip:true
     Image{anchors.fill:parent;source:musicbox.currentTrack.thumbnail||"";asynchronous:true;fillMode:Image.PreserveAspectCrop}
     Mb.AnimatedArtwork{anchors.fill:parent;visible:w.active&&!musicbox.videoMode&&!musicbox.connectRemoteActive;track:musicbox.currentTrack}
    }
    RowLayout{Layout.fillWidth:true;spacing:10
     ColumnLayout{Layout.fillWidth:true;spacing:2
      MarqueeLabel{objectName:"sideTitleMarquee";Layout.fillWidth:true;text:musicbox.currentTrack.title||"";color:w.fg;font.bold:true;font.pixelSize:16}
      MarqueeLabel{objectName:"sideArtistMarquee";Layout.fillWidth:true;text:musicbox.currentTrack.artist||"";color:w.muted;font.pixelSize:12}
     }
     PlayerButton{iconSource:musicbox.currentFavorite?"icons/heart_filled.svg":"icons/heart.svg";iconColor:musicbox.currentFavorite?w.accent:w.muted;ToolTip.visible:hovered;ToolTip.text:musicbox.currentFavorite?qsTr("Quitar de favoritas"):qsTr("Agregar a favoritas");onClicked:musicbox.toggleFavorite()}
    }
   }
   Rectangle{visible:sidePlayer.upcoming.length>0;Layout.fillWidth:true;Layout.preferredHeight:1;color:w.line;opacity:0.55}
   ColumnLayout{visible:sidePlayer.upcoming.length>0;Layout.fillWidth:true;Layout.fillHeight:true;Layout.preferredWidth:0;spacing:6
    RowLayout{Layout.fillWidth:true;spacing:6
     Label{text:qsTr("A continuación");color:w.muted;font.pixelSize:11;font.bold:true;font.capitalization:Font.AllUppercase;font.letterSpacing:0.8}
     Item{Layout.fillWidth:true}
     Rectangle{visible:musicbox.shuffleOn;radius:9;color:Mb.Theme.accentSoft;implicitHeight:18;implicitWidth:shufBadge.implicitWidth+12
      Label{id:shufBadge;anchors.centerIn:parent;text:qsTr("Aleatorio");color:w.accent;font.pixelSize:10;font.bold:true}
     }
     Rectangle{visible:musicbox.repeatMode>0;radius:9;color:Mb.Theme.accentSoft;implicitHeight:18;implicitWidth:repBadge.implicitWidth+12
      Label{id:repBadge;anchors.centerIn:parent;text:musicbox.repeatMode===2?qsTr("Repetir canción"):qsTr("Repetir cola");color:w.accent;font.pixelSize:10;font.bold:true}
     }
    }
    ListView{Layout.fillWidth:true;Layout.fillHeight:true;Layout.preferredWidth:0;clip:true;spacing:2;model:sidePlayer.upcoming
     delegate:AbstractButton{id:sideUpRow;width:ListView.view.width;height:48;hoverEnabled:true
      onClicked:{if(modelData.repeating){musicbox.seek(0);if(!musicbox.playing)musicbox.togglePlayback()}else{musicbox.playQueueIndex(modelData.queueIndex!==undefined?modelData.queueIndex:(musicbox.queueIndex+1+index))}}
      background:Rectangle{radius:10;color:sideUpRow.down?Mb.Theme.accentSoft:(modelData.repeating?Mb.Theme.accentSoft:(sideUpRow.hovered?w.card:"transparent"));Behavior on color{ColorAnimation{duration:110}}}
      contentItem:RowLayout{anchors.fill:parent;anchors.leftMargin:6;anchors.rightMargin:6;spacing:10
       RoundedArtwork{Layout.preferredWidth:36;Layout.preferredHeight:36;radius:8;color:w.card;clip:true
        Image{anchors.fill:parent;source:modelData.thumbnail||"";fillMode:Image.PreserveAspectCrop;asynchronous:true}
       }
       ColumnLayout{Layout.fillWidth:true;spacing:1
        Label{Layout.fillWidth:true;text:modelData.title||"";color:modelData.repeating?w.accent:w.fg;font.pixelSize:12;font.weight:Font.Medium;elide:Text.ElideRight}
        Label{Layout.fillWidth:true;text:modelData.artist||"";color:w.muted;font.pixelSize:11;elide:Text.ElideRight}
       }
       Image{visible:!!modelData.repeating;Layout.preferredWidth:15;Layout.preferredHeight:15;source:"icons/repeat_one.svg";sourceSize.width:30;sourceSize.height:30;layer.enabled:true;layer.effect:MultiEffect{colorization:1;colorizationColor:w.accent}}
      }
     }
    }
   }
   Item{visible:sidePlayer.upcoming.length===0;Layout.fillHeight:true}
   Rectangle{Layout.fillWidth:true;Layout.preferredHeight:1;color:w.line;opacity:0.55}
   ColumnLayout{Layout.fillWidth:true;spacing:10
    RowLayout{Layout.fillWidth:true;spacing:8
     Label{text:w.clock(musicbox.playerPosition);color:w.muted;font.pixelSize:10}
     PlayerSlider{waveBar:true;fillGradient:true;Layout.fillWidth:true;from:0;to:Math.max(1,musicbox.playerDuration);value:musicbox.playerPosition;onMoved:musicbox.seek(value)}
     Label{text:w.clock(musicbox.playerDuration);color:w.muted;font.pixelSize:10}
    }
    RowLayout{Layout.alignment:Qt.AlignHCenter;spacing:10
     PlayerButton{iconSource:"icons/shuffle.svg";iconColor:musicbox.shuffleOn?w.accent:w.muted;ToolTip.visible:hovered;ToolTip.text:qsTr("Aleatorio");onClicked:musicbox.toggleShuffle()}
     PlayerButton{iconSource:"icons/previous.svg";ToolTip.visible:hovered;ToolTip.text:qsTr("Anterior");onClicked:musicbox.skip(-1)}
     PlayerButton{implicitWidth:44;implicitHeight:44;busy:musicbox.playerLoading;enabled:!busy;iconColor:w.panel;iconSource:musicbox.playing?"icons/pause.svg":"icons/play.svg";onClicked:musicbox.togglePlayback();background:Rectangle{radius:22;color:w.fg}}
     PlayerButton{iconSource:"icons/next.svg";ToolTip.visible:hovered;ToolTip.text:qsTr("Siguiente");onClicked:musicbox.skip(1)}
     PlayerButton{iconSource:musicbox.repeatMode===2?"icons/repeat_one.svg":"icons/repeat.svg";iconColor:musicbox.repeatMode?w.accent:w.muted;ToolTip.visible:hovered;ToolTip.text:qsTr("Repetición");onClicked:musicbox.cycleRepeat()}
    }
    RowLayout{Layout.fillWidth:true;spacing:2
     PlayerButton{implicitWidth:30;implicitHeight:30;iconSize:17;visible:musicbox.videoAvailable&&!musicbox.connectRemoteActive;iconSource:"icons/video.svg";iconColor:musicbox.videoMode?w.accent:w.muted;ToolTip.visible:hovered;ToolTip.text:qsTr("Ver video");onClicked:{if(!musicbox.videoMode)w.expanded=true;musicbox.setVideoMode(!musicbox.videoMode)}}
     PlayerButton{implicitWidth:30;implicitHeight:30;iconSize:17;visible:musicbox.lyrics.available;iconSource:"icons/lyrics.svg";iconColor:w.sideLyricsOpen?w.accent:w.muted;ToolTip.visible:hovered;ToolTip.text:qsTr("Letra");onClicked:musicbox.lyrics.toggle()}
     PlayerButton{implicitWidth:30;implicitHeight:30;iconSize:17;iconSource:"icons/queue.svg";iconColor:w.sideQueueOpen?w.accent:w.muted;ToolTip.visible:hovered;ToolTip.text:qsTr("Cola");onClicked:w.toggleQueuePanel()}
     Item{implicitWidth:30;implicitHeight:30
      PlayerButton{anchors.fill:parent;iconSize:17;iconSource:musicbox.connectDeviceIcon;iconColor:musicbox.connectRemoteActive?w.accent:(musicbox.connectOtherCount>0?w.fg:w.muted);ToolTip.visible:hovered;ToolTip.text:musicbox.connectRemoteActive?(qsTr("Escuchando en ")+musicbox.connectDeviceName):qsTr("Dispositivos");onClicked:connectPopup.visible?connectPopup.close():connectPopup.open()}
      Rectangle{visible:musicbox.connectRemoteActive||musicbox.connectOtherCount>0;width:6;height:6;radius:3;color:w.accent;anchors.right:parent.right;anchors.top:parent.top;anchors.rightMargin:3;anchors.topMargin:3;border.width:1;border.color:w.color}
     }
     Item{Layout.fillWidth:true}
     PlayerButton{implicitWidth:28;implicitHeight:28;iconSize:16;iconSource:musicbox.muted||musicbox.volume===0?"icons/volume_muted.svg":"icons/volume.svg";onClicked:musicbox.toggleMute()}
     PlayerSlider{Layout.preferredWidth:Math.min(96,Math.max(48,sidePlayer.width-250));from:0;to:1;value:musicbox.volume;onMoved:musicbox.setVolume(value)}
     PlayerButton{id:sideMoreButton;implicitWidth:30;implicitHeight:30;iconSize:17;iconSource:"icons/more.svg";ToolTip.visible:hovered;ToolTip.text:qsTr("Más opciones");onClicked:playerTrackMenu.popup(sideMoreButton,sideMoreButton.width-playerTrackMenu.implicitWidth,-playerTrackMenu.implicitHeight)}
     PlayerButton{implicitWidth:30;implicitHeight:30;iconSize:17;iconSource:"icons/expand.svg";ToolTip.visible:hovered;ToolTip.text:qsTr("Ampliar reproductor");onClicked:w.expanded=true}
    }
   }
  }
 }

 Rectangle{id:sideDrawerPanel;objectName:"sideDrawerPanel";visible:w.sideDrawerOpen;anchors.top:parent.top;anchors.bottom:parent.bottom;anchors.right:parent.right;width:w.sideDrawerWidth;color:w.color;z:12;clip:true
  Rectangle{anchors.top:parent.top;anchors.bottom:parent.bottom;anchors.left:parent.left;width:1;color:w.line;opacity:0.65}
  Mb.LyricsPanel{anchors.fill:parent;anchors.margins:18;visible:w.sideLyricsOpen&&musicbox.lyrics.available;onCloseRequested:{w.sideLyricsOpen=false;musicbox.lyrics.setOpen(false)}}
  Mb.QueuePanel{anchors.fill:parent;anchors.margins:18;visible:w.sideQueueOpen;onCloseRequested:w.sideQueueOpen=false}
 }

 Rectangle {
  id:largePlayer;objectName:"largePlayer";anchors.fill:parent;z:25;visible:w.expanded;color:w.panel
  property bool coverImmersive:false
  property bool zoomVideo:false
  readonly property string originalArtwork:musicbox.currentTrack.thumbnail||""
  property bool fallbackArtwork:false
  onOriginalArtworkChanged:fallbackArtwork=false
  readonly property string artwork: {
   if(fallbackArtwork)return originalArtwork
   if(/^https:\/\/[^/]*\.googleusercontent\.com\//.test(originalArtwork))return originalArtwork.replace(/=w\d+-h\d+.*$/,"=w1000-h1000")
   if(/^https:\/\/i\.ytimg\.com\/vi\//.test(originalArtwork))return originalArtwork.replace(/\/(hq|mq|sd)default\.jpg$/,"/maxresdefault.jpg")
   return originalArtwork
  }
  function setCoverZoom(value){
   coverImmersive=value
   if(musicbox.videoMode)zoomVideo=value
   else musicbox.setZoomMp3(value)
  }
  property bool lyricsShown:musicbox.lyricsShown
  property real coverProgress:coverImmersive?1:0
  Rectangle{id:largeCoverMask;visible:false;width:largeCover.width;height:largeCover.height;radius:20;layer.enabled:true}
  // El zoom llega hasta el borde de la columna del reproductor (la letra no queda tapada por la portada).
  readonly property real zoomRight:largeLyrics.open?28+leftColumn.x+leftColumn.width+19:largePlayer.width
  Behavior on coverProgress{NumberAnimation{duration:320;easing.type:Easing.OutCubic}}
  onVisibleChanged:{if(visible){coverImmersive=musicbox.videoMode?zoomVideo:musicbox.zoomMp3;lyricsShown=musicbox.lyricsShown}else{coverImmersive=false;playlistSwitcherPopup.close()}}
  Connections{target:musicbox;function onPlayerChanged(){if(largePlayer.lyricsShown!==musicbox.lyricsShown)largePlayer.lyricsShown=musicbox.lyricsShown}}
  Connections{target:musicbox;function onVideoModeChanged(){if(largePlayer.visible)largePlayer.coverImmersive=musicbox.videoMode?largePlayer.zoomVideo:musicbox.zoomMp3}}
  Rectangle{
   objectName:"immersiveArtwork";visible:largePlayer.coverProgress>0||musicbox.videoMode;clip:true;color:w.card
   x:(28+leftColumn.x+largeCover.x)*(1-largePlayer.coverProgress);y:(28+playerColumns.y+leftColumn.y+largeCover.y)*(1-largePlayer.coverProgress)
   width:largeCover.width+(largePlayer.zoomRight-largeCover.width)*largePlayer.coverProgress
   height:largeCover.height+((28+playerColumns.y+leftColumn.y+largeTitle.y)-largeCover.height)*largePlayer.coverProgress
   radius:20*(1-largePlayer.coverProgress)
   // En una ventana ancha la portada entera no llena el marco: el resto se rellena con la misma portada difuminada, así se aprovecha todo el espacio.
   Image{id:immersiveBackdrop;anchors.fill:parent;source:largePlayer.artwork;fillMode:Image.PreserveAspectCrop;asynchronous:true;visible:!musicbox.videoMode&&largePlayer.coverProgress>0.001&&width/Math.max(1,height)>1.25;opacity:Math.min(1,largePlayer.coverProgress*1.4);layer.enabled:visible;layer.effect:MultiEffect{blurEnabled:true;blur:1.0;blurMax:64;brightness:-0.22;saturation:0.1}}
   // Una portada cuadrada se ve entera y a todo el ancho al ampliar; recortarla en un marco alto le cortaba el texto.
   Image{id:immersiveImage;anchors.fill:parent;source:largePlayer.artwork;visible:!musicbox.videoMode;fillMode:(largePlayer.coverProgress>0.001&&implicitHeight>0&&Math.abs(implicitWidth/implicitHeight-1)<.12)?Image.PreserveAspectFit:Image.PreserveAspectCrop}
   Mb.AnimatedArtwork{anchors.fill:parent;visible:largePlayer.coverImmersive&&w.active&&!musicbox.videoMode;track:musicbox.currentTrack}
   Rectangle{anchors{left:parent.left;right:parent.right;top:parent.top}height:120;z:2;opacity:musicbox.videoMode?1:largePlayer.coverProgress;gradient:Gradient{GradientStop{position:0;color:"#99000000"}GradientStop{position:1;color:"transparent"}}}
   Rectangle{anchors{left:parent.left;right:parent.right;bottom:parent.bottom}height:Math.min(190,parent.height*.36);z:2;opacity:musicbox.videoMode?1:largePlayer.coverProgress;gradient:Gradient{GradientStop{position:0;color:"transparent"}GradientStop{position:1;color:w.panel}}}
   Mb.VideoPanel{anchors.fill:parent;zoomed:largePlayer.coverImmersive}
   MouseArea{z:3;anchors.fill:parent;onClicked:largePlayer.setCoverZoom(!largePlayer.coverImmersive)}
  }
  ColumnLayout{anchors.fill:parent;anchors.margins:28;spacing:14
   RowLayout{Layout.fillWidth:true
    RowLayout{Layout.fillWidth:true;Layout.preferredWidth:1;spacing:6
     Rectangle{
      id:playlistSwitcherButton;objectName:"playlistSwitcherButton"
      readonly property bool canSwitch:musicbox.visiblePlaylists.length>0
      readonly property string sourceDisplay:musicbox.playbackSourceName!==""?qsTr(musicbox.playbackSourceKind)+" · "+musicbox.playbackSourceName:qsTr(musicbox.playbackSourceKind)
      Layout.maximumWidth:Math.min(340,Math.max(204,playingFromMetrics.advanceWidth+(canSwitch?48:30),sourceTextCol.implicitWidth+(canSwitch?44:24)))
      Layout.preferredWidth:Layout.maximumWidth
      implicitHeight:44;radius:22
      color:playlistSwitcherPopup.visible?Mb.Theme.accentSoft:(switcherMouse.containsMouse?(musicbox.darkMode?"#E61C2230":"#F2FFFFFF"):(musicbox.darkMode?"#D910141D":"#E6FFFFFF"))
      border.width:1
      border.color:playlistSwitcherPopup.visible?w.accent:(switcherMouse.containsMouse?(musicbox.darkMode?"#73FFFFFF":"#40000000"):(musicbox.darkMode?"#4DFFFFFF":"#29000000"))
      scale:switcherMouse.pressed&&canSwitch?.97:1
      Behavior on color{ColorAnimation{duration:150}}
      Behavior on border.color{ColorAnimation{duration:150}}
      Behavior on scale{NumberAnimation{duration:110;easing.type:Easing.OutCubic}}
      Behavior on Layout.preferredWidth{NumberAnimation{duration:220;easing.type:Easing.OutCubic}}
      RowLayout{anchors.fill:parent;anchors.leftMargin:14;anchors.rightMargin:playlistSwitcherButton.canSwitch?12:14;spacing:8
       ColumnLayout{id:sourceTextCol;Layout.fillWidth:true;spacing:1
        TextMetrics{id:playingFromMetrics;font:playingFromLabel.font;text:playingFromLabel.text}
        Label{id:playingFromLabel;objectName:"playingFromLabel";Layout.fillWidth:true;text:qsTr("Reproduciendo desde").toUpperCase();color:musicbox.darkMode?"#B8C0CC":"#4A5364";font.pixelSize:10;font.bold:true;font.letterSpacing:1.3;elide:Text.ElideRight}
        Label{id:playingFromNameLabel;objectName:"playingFromName";Layout.fillWidth:true;text:playlistSwitcherButton.sourceDisplay;color:playlistSwitcherPopup.visible?w.accent:w.fg;font.bold:true;font.pixelSize:13;elide:Text.ElideRight
         onTextChanged:sourceFadeAnim.restart()
         NumberAnimation on opacity{id:sourceFadeAnim;from:0.25;to:1;duration:200;easing.type:Easing.OutCubic;running:false}
        }
       }
       Mb.Icon{visible:playlistSwitcherButton.canSwitch;name:"chevron";size:13;tint:playlistSwitcherPopup.visible?w.accent:w.fg;rotation:playlistSwitcherPopup.visible?180:0;Behavior on rotation{NumberAnimation{duration:180;easing.type:Easing.OutCubic}}}
      }
      MouseArea{id:switcherMouse;anchors.fill:parent;hoverEnabled:true;enabled:playlistSwitcherButton.canSwitch;cursorShape:enabled?Qt.PointingHandCursor:Qt.ArrowCursor;onClicked:if(playlistSwitcherPopup.visible)playlistSwitcherPopup.close();else playlistSwitcherPopup.open()}
      ToolTip.visible:switcherMouse.containsMouse&&playlistSwitcherButton.canSwitch;ToolTip.delay:350;ToolTip.text:qsTr("Cambiar de playlist")
      Popup{
       id:playlistSwitcherPopup;objectName:"playlistSwitcherPopup"
       x:0;y:playlistSwitcherButton.height+6
       width:Math.min(320,Math.max(250,w.width-56))
       height:Math.min(360,switcherCol.implicitHeight+24)
       padding:12;focus:true;closePolicy:Popup.CloseOnEscape|Popup.CloseOnPressOutside
       enter:Transition{ParallelAnimation{NumberAnimation{property:"opacity";from:0;to:1;duration:160}NumberAnimation{property:"scale";from:.95;to:1;duration:200;easing.type:Easing.OutCubic}}}
       exit:Transition{ParallelAnimation{NumberAnimation{property:"opacity";to:0;duration:110}NumberAnimation{property:"scale";to:.97;duration:110}}}
       background:Rectangle{radius:18;color:w.panel;border.width:1;border.color:w.line}
       contentItem:ColumnLayout{id:switcherCol;spacing:8
        RowLayout{Layout.fillWidth:true;Label{Layout.fillWidth:true;text:qsTr("Playlists");color:w.fg;font.pixelSize:15;font.bold:true}IconButton{implicitWidth:28;implicitHeight:28;iconSource:"icons/close.svg";iconSize:13;onClicked:playlistSwitcherPopup.close()}}
        ListView{id:switcherList;objectName:"playlistSwitcherList";Layout.fillWidth:true;Layout.preferredHeight:Math.min(contentHeight,270);clip:true;spacing:4;model:musicbox.visiblePlaylists;ScrollBar.vertical:SolidBar{}
         delegate:ItemDelegate{id:swRow;width:switcherList.width-(switcherList.contentHeight>switcherList.height?10:0);height:52;hoverEnabled:true
          readonly property bool activePlaylist:musicbox.playbackSourceKind==="Playlist"&&musicbox.playbackSourceName===modelData.name
          onClicked:{var target=modelData.name;playlistSwitcherPopup.close();w.libraryFilter="playlists";w.libraryFolder="";w.libraryPlaylist=target;musicbox.switchPlaybackPlaylist(target)}
          contentItem:RowLayout{spacing:10
           Rectangle{Layout.preferredWidth:38;Layout.preferredHeight:38;radius:8;color:w.card;clip:true
            Image{id:swCover;anchors.fill:parent;source:modelData.thumbnail||"";fillMode:Image.PreserveAspectCrop;asynchronous:true}
            Icon{anchors.centerIn:parent;source:"icons/playlist.svg";size:18;visible:swCover.status!==Image.Ready}
           }
           ColumnLayout{Layout.fillWidth:true;spacing:1
            Label{Layout.fillWidth:true;text:modelData.name;color:swRow.activePlaylist?w.accent:w.fg;font.bold:swRow.activePlaylist;font.pixelSize:13;elide:Text.ElideRight}
            Label{Layout.fillWidth:true;text:(modelData.subtitle||"")+((modelData.plays||0)>0?" · 🎧 "+modelData.plays:"");color:w.muted;font.pixelSize:11;elide:Text.ElideRight}
           }
           Mb.Icon{visible:swRow.activePlaylist;name:"check";size:16;tint:w.accent}
          }
          background:Rectangle{radius:12;color:swRow.down?Mb.Theme.accentSoft:(swRow.hovered||swRow.activePlaylist?(musicbox.darkMode?"#24FFFFFF":"#12000000"):"transparent");Behavior on color{ColorAnimation{duration:110}}}
         }
        }
       }
      }
     }
     IconButton{objectName:"prevPlaybackPlaylistButton";visible:musicbox.visiblePlaylists.length>1;implicitWidth:30;implicitHeight:30;iconSource:"icons/prev_page.svg";iconSize:14;Accessible.name:qsTr("Playlist anterior");ToolTip.visible:hovered;ToolTip.text:Accessible.name;onClicked:{musicbox.stepPlaybackPlaylist(-1);if(musicbox.playbackSourceKind==="Playlist"&&musicbox.playbackSourceName!==""){w.libraryFilter="playlists";w.libraryFolder="";w.libraryPlaylist=musicbox.playbackSourceName}}}
     IconButton{objectName:"nextPlaybackPlaylistButton";visible:musicbox.visiblePlaylists.length>1;implicitWidth:30;implicitHeight:30;iconSource:"icons/next_page.svg";iconSize:14;Accessible.name:qsTr("Playlist siguiente");ToolTip.visible:hovered;ToolTip.text:Accessible.name;onClicked:{musicbox.stepPlaybackPlaylist(1);if(musicbox.playbackSourceKind==="Playlist"&&musicbox.playbackSourceName!==""){w.libraryFilter="playlists";w.libraryFolder="";w.libraryPlaylist=musicbox.playbackSourceName}}}
     Item{Layout.fillWidth:true}
    }
    Rectangle{objectName:"modeSelector";implicitHeight:42;implicitWidth:modeRow.implicitWidth+12;radius:21;color:musicbox.darkMode?"#D910141D":"#EBFFFFFF";border.width:1;border.color:musicbox.darkMode?"#59FFFFFF":"#38000000";Behavior on implicitWidth{NumberAnimation{duration:260;easing.type:Easing.OutCubic}}
     Row{id:modeRow;anchors.centerIn:parent;spacing:4
      ModeChip{label:"MP3";active:!musicbox.videoMode;onClicked:musicbox.setVideoMode(false)}
      ModeChip{label:"MP4";shown:musicbox.videoAvailable;active:musicbox.videoMode;onClicked:musicbox.setVideoMode(true)}
      ModeChip{label:qsTr("Letra");shown:musicbox.lyrics.available;active:largePlayer.lyricsShown;onClicked:{var next=!largePlayer.lyricsShown;largePlayer.lyricsShown=next;musicbox.setLyricsShown(next);musicbox.lyrics.setOpen(next)}}
     }
    }
    Item{Layout.fillWidth:true;Layout.preferredWidth:1}
    PlayerButton{iconSource:"icons/collapse.svg";onClicked:w.expanded=false}
   }
   RowLayout{id:playerColumns;Layout.fillWidth:true;Layout.fillHeight:true;spacing:38
    ColumnLayout{id:leftColumn;Layout.fillWidth:true;Layout.fillHeight:true;spacing:12
     Item{Layout.fillHeight:true;Layout.minimumHeight:0}
     Rectangle{id:largeCover;objectName:"largeCover";opacity:musicbox.videoMode?0:1-largePlayer.coverProgress;Layout.alignment:Qt.AlignHCenter;
      // Con vídeo el marco es 16:9 y usa todo el ancho posible; antes el clip quedaba pequeño dentro de un cuadrado con bandas negras.
      Layout.preferredWidth:musicbox.videoMode?Math.max(160,Math.min(leftColumn.width,(leftColumn.height-246)*16/9)):Math.max(120,Math.min(leftColumn.width,leftColumn.height-246));Layout.preferredHeight:musicbox.videoMode?width*9/16:width;color:w.card;radius:20;clip:true;layer.enabled:true;layer.effect:MultiEffect{maskEnabled:true;maskSource:largeCoverMask}
      Image{id:largeCoverImage;objectName:"largeCoverImage";readonly property bool cropFill:fillMode===Image.PreserveAspectCrop;anchors.fill:parent;source:largePlayer.artwork;asynchronous:true;fillMode:Image.PreserveAspectCrop;onStatusChanged:if(status===Image.Error)largePlayer.fallbackArtwork=true}
      Mb.AnimatedArtwork{anchors.fill:parent;visible:w.expanded&&w.active&&!musicbox.videoMode&&!largePlayer.coverImmersive;track:musicbox.currentTrack}
      MouseArea{z:3;anchors.fill:parent;onClicked:largePlayer.setCoverZoom(!largePlayer.coverImmersive)}
     }
     Label{id:largeTitle;Layout.fillWidth:true;text:musicbox.currentTrack.title||"";color:w.fg;font.bold:true;font.pixelSize:24;horizontalAlignment:Text.AlignHCenter;elide:Text.ElideRight}
     Label{Layout.fillWidth:true;text:musicbox.currentTrack.artist||"";color:w.muted;font.pixelSize:16;horizontalAlignment:Text.AlignHCenter;elide:Text.ElideRight}
     Label{objectName:"playerExpandedCaption";Layout.fillWidth:true;visible:text.length>0;text:musicbox.lyrics.activeText!==""?"♪  "+musicbox.lyrics.activeText:"";color:w.accent;horizontalAlignment:Text.AlignHCenter;elide:Text.ElideRight}
     RowLayout{Layout.fillWidth:true
      Label{text:w.clock(musicbox.playerPosition);color:w.muted}
      PlayerSlider{waveBar:true;Layout.fillWidth:true;from:0;to:Math.max(1,musicbox.playerDuration);value:musicbox.playerPosition;onMoved:musicbox.seek(value)}
      Label{text:w.clock(musicbox.playerDuration);color:w.muted}
     }
     // Una sola fila: favorito y cola a la izquierda, transporte al centro, video, más y volumen a la derecha.
     RowLayout{Layout.fillWidth:true;spacing:8
      Row{Layout.preferredWidth:1;Layout.fillWidth:true;spacing:4
       PlayerButton{iconSource:musicbox.currentFavorite?"icons/heart_filled.svg":"icons/heart.svg";onClicked:musicbox.toggleFavorite()}
       PlayerButton{iconSource:"icons/queue.svg";onClicked:queueDrawer.open()}
       PlayerButton{objectName:"connectButtonLarge";iconSource:musicbox.connectDeviceIcon;iconColor:musicbox.connectRemoteActive?w.accent:(musicbox.connectOtherCount>0?w.fg:w.muted);ToolTip.visible:hovered;ToolTip.text:musicbox.connectRemoteActive?(qsTr("Escuchando en ")+musicbox.connectDeviceName):qsTr("Dispositivos");onClicked:connectPopup.visible?connectPopup.close():connectPopup.open()}
      }
      RowLayout{spacing:14
       PlayerButton{iconSource:"icons/shuffle.svg";iconColor:musicbox.shuffleOn?w.accent:w.muted;onClicked:musicbox.toggleShuffle()}
       PlayerButton{iconSource:"icons/previous.svg";onClicked:musicbox.skip(-1)}
       PlayerButton{implicitWidth:60;implicitHeight:60;busy:musicbox.playerLoading;enabled:!busy;iconColor:w.panel;iconSource:musicbox.playing?"icons/pause.svg":"icons/play.svg";onClicked:musicbox.togglePlayback();background:Rectangle{radius:30;color:w.fg}}
       PlayerButton{iconSource:"icons/next.svg";onClicked:musicbox.skip(1)}
       PlayerButton{iconSource:musicbox.repeatMode===2?"icons/repeat_one.svg":"icons/repeat.svg";iconColor:musicbox.repeatMode?w.accent:w.muted;onClicked:musicbox.cycleRepeat()}
      }
      RowLayout{Layout.preferredWidth:1;Layout.fillWidth:true;spacing:4;layoutDirection:Qt.LeftToRight
       Item{Layout.fillWidth:true}
       PlayerButton{iconSource:"icons/more.svg";onClicked:playerTrackMenu.popup()}
       PlayerButton{iconSource:musicbox.muted?"icons/volume_muted.svg":"icons/volume.svg";onClicked:musicbox.toggleMute()}
       PlayerSlider{Layout.preferredWidth:Math.min(110,Math.max(60,leftColumn.width*.14));from:0;to:1;value:musicbox.volume;onMoved:musicbox.setVolume(value)}
      }
     }
    }
    Mb.LyricsPanel{id:largeLyrics;objectName:"largeLyricsPanel";readonly property bool open:musicbox.lyrics.available&&largePlayer.lyricsShown;visible:Layout.preferredWidth>1;opacity:open?1:0;clip:true;Layout.leftMargin:open?0:-38;Layout.preferredWidth:open?Math.min(420,w.width*.4):0;Layout.fillHeight:true;Behavior on Layout.preferredWidth{NumberAnimation{duration:300;easing.type:Easing.OutCubic}}Behavior on Layout.leftMargin{NumberAnimation{duration:300;easing.type:Easing.OutCubic}}Behavior on opacity{NumberAnimation{duration:240}}onCloseRequested:{largePlayer.lyricsShown=false;musicbox.setLyricsShown(false);musicbox.lyrics.setOpen(false)}}
   }
  }
 }
 Shortcut{sequence:"Escape";enabled:w.expanded;onActivated:if(largePlayer.coverImmersive){largePlayer.setCoverZoom(false)}else w.expanded=false}

 property bool closeAfterCancel:false
 onClosing:function(close){if(musicbox.downloadRunning){close.accepted=false;closeDownloadDialog.open()}}
 Connections{target:musicbox;function onDownloadStateChanged(){if(w.closeAfterCancel&&!musicbox.downloadRunning)Qt.quit()}}
 Mb.MbDialog{id:closeDownloadDialog;backdropSource:applicationContent;width:Math.min(420,w.width-60);height:closeColumn.implicitHeight+48
  ColumnLayout{id:closeColumn;anchors.fill:parent;anchors.margins:24;spacing:14
   Label{text:qsTr("Cerrar");color:w.fg;font.pixelSize:18;font.bold:true}
   Label{Layout.fillWidth:true;text:qsTr("Hay una descarga en curso. ¿Cancelar y cerrar?");color:w.muted;wrapMode:Text.WordWrap}
   RowLayout{Layout.fillWidth:true;Item{Layout.fillWidth:true}
    Mb.PillButton{text:qsTr("No");onClicked:closeDownloadDialog.close()}
    Mb.PillButton{text:qsTr("Cancelar y cerrar");variant:"danger";onClicked:{closeDownloadDialog.close();w.closeAfterCancel=true;musicbox.cancelDownload()}}
   }
  }
 }
 Shortcut{sequence:"Ctrl+L";onActivated:{w.page=2;downloadsPage.focusLinks()}}
 Shortcut{sequence:"Ctrl+Return";onActivated:{if(w.page===2)downloadsPage.startDownload()}}
 Popup{
  id:connectPopup;objectName:"connectPopup"
  parent:Overlay.overlay
  x:Math.max(16,w.sideLayout&&!w.expanded?Math.min(w.width-width-16,w.width-w.sideDrawerWidth-width-16):Math.min(w.width-width-20,w.width-width-96))
  y:Math.max(20,w.height-height-(w.expanded?92:(w.sideLayout?58:108)))
  width:320;padding:16;modal:false;closePolicy:Popup.CloseOnEscape|Popup.CloseOnPressOutside
  onOpened:musicbox.refreshConnect()
  enter:Transition{NumberAnimation{property:"opacity";from:0;to:1;duration:110;easing.type:Easing.OutCubic}}
  exit:Transition{NumberAnimation{property:"opacity";from:1;to:0;duration:90;easing.type:Easing.InCubic}}
  background:Rectangle{radius:16;color:w.panel;border.width:1;border.color:musicbox.darkMode?Mb.Theme.adaptiveColor("#303137"):Mb.Theme.adaptiveColor("#D8DDE5")}
  contentItem:ColumnLayout{
   spacing:10
   RowLayout{Layout.fillWidth:true;spacing:8
    Icon{source:"icons/devices.svg";customColor:w.accent;size:18}
    ColumnLayout{Layout.fillWidth:true;spacing:1
     Label{text:qsTr("Dispositivos");color:w.fg;font.bold:true;font.pixelSize:15}
     Label{Layout.fillWidth:true;elide:Text.ElideRight;text:musicbox.connectRemoteActive?(qsTr("Escuchando en ")+musicbox.connectDeviceName):qsTr("Escuchando en este equipo");color:musicbox.connectRemoteActive?w.accent:w.muted;font.pixelSize:11}
    }
   }
   Repeater{
    model:musicbox.connectDevices
    delegate:Rectangle{
     Layout.fillWidth:true;implicitHeight:56;radius:12
     color:modelData.selected?(musicbox.darkMode?Qt.rgba(w.accent.r,w.accent.g,w.accent.b,0.16):Qt.rgba(w.accent.r,w.accent.g,w.accent.b,0.12)):(devHover.hovered?w.card:"transparent")
     border.width:modelData.selected?1:0
     border.color:Qt.rgba(w.accent.r,w.accent.g,w.accent.b,0.55)
     HoverHandler{id:devHover}
     MouseArea{anchors.fill:parent;cursorShape:Qt.PointingHandCursor;onClicked:{if(!modelData.selected)musicbox.selectConnectDevice(modelData.id);connectPopup.close()}}
     RowLayout{anchors.fill:parent;anchors.leftMargin:10;anchors.rightMargin:10;spacing:10
      Rectangle{Layout.preferredWidth:34;Layout.preferredHeight:34;radius:17;color:modelData.selected?Qt.rgba(w.accent.r,w.accent.g,w.accent.b,0.22):w.card
       Icon{anchors.centerIn:parent;source:modelData.icon;customColor:modelData.selected?w.accent:w.fg;size:17}
      }
      ColumnLayout{Layout.fillWidth:true;spacing:2
       Label{Layout.fillWidth:true;elide:Text.ElideRight;text:modelData.name;color:modelData.selected?w.accent:w.fg;font.bold:true;font.pixelSize:13}
       Label{Layout.fillWidth:true;elide:Text.ElideRight;text:modelData.statusText;color:w.muted;font.pixelSize:11}
      }
      Rectangle{implicitHeight:24;implicitWidth:actionLbl.implicitWidth+16;radius:12;color:modelData.selected?"transparent":w.card
       Label{id:actionLbl;anchors.centerIn:parent;text:modelData.selected?(modelData.playing?"● "+modelData.actionLabel:modelData.actionLabel):modelData.actionLabel;color:modelData.selected?w.accent:w.muted;font.bold:true;font.pixelSize:11}
      }
     }
    }
   }
   Label{visible:musicbox.connectOtherCount===0;Layout.fillWidth:true;wrapMode:Text.WordWrap;text:musicbox.signedIn?qsTr("Abre MusicBox en tu teléfono o en la Web con tu cuenta para controlar o cambiar la reproducción al instante."):qsTr("Inicia sesión para conectar y controlar MusicBox entre tus dispositivos.");color:w.muted;font.pixelSize:11}
  }
 }

 Drawer{id:queueDrawer;objectName:"queueDrawer";edge:Qt.RightEdge;width:Math.min(420,w.width*.45);height:w.height;modal:false;interactive:true;onOpened:if(lyricsDrawer.opened)lyricsDrawer.close();background:Rectangle{color:w.panel;border.color:musicbox.darkMode?Mb.Theme.adaptiveColor("#303137"):Mb.Theme.adaptiveColor("#D8DDE5")}Mb.QueuePanel{anchors.fill:parent;anchors.margins:18;onCloseRequested:queueDrawer.close()}}
 Drawer{id:lyricsDrawer;objectName:"lyricsDrawer";edge:Qt.RightEdge;width:Math.min(430,Math.max(320,w.width*.45));height:w.height;modal:false;interactive:true;onOpened:{if(queueDrawer.opened)queueDrawer.close();musicbox.lyrics.setOpen(true)}onClosed:musicbox.lyrics.setOpen(false);background:Rectangle{color:w.panel;border.color:musicbox.darkMode?Mb.Theme.adaptiveColor("#303137"):Mb.Theme.adaptiveColor("#D8DDE5")}Mb.LyricsPanel{anchors.fill:parent;anchors.margins:18;onCloseRequested:lyricsDrawer.close()}}
 Connections{target:musicbox.lyrics;function onChanged(){if(w.sideLayout&&!w.expanded){if(musicbox.lyrics.open&&!w.sideLyricsOpen){w.sideQueueOpen=false;w.sideLyricsOpen=true}else if(!musicbox.lyrics.open&&w.sideLyricsOpen){w.sideLyricsOpen=false}}else{if(musicbox.lyrics.open&&!lyricsDrawer.opened&&!w.expanded){if(queueDrawer.opened)queueDrawer.close();lyricsDrawer.open()}else if(!musicbox.lyrics.open&&lyricsDrawer.opened){lyricsDrawer.close()}}}}
 AppDialog{id:confirmAutoDlDialog;Overlay.modal:Mb.ModalBackdrop{sourceItem:applicationContent}property string sectionToDisable:"";anchors.centerIn:parent;width:370;modal:true;padding:0;topPadding:0;bottomPadding:0;leftPadding:0;rightPadding:0;background:Rectangle{radius:20;color:w.panel;border.width:1;border.color:w.line}contentItem:ColumnLayout{spacing:14;Item{height:8}Text{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;text:qsTr("¿Desactivar auto-descarga?");color:w.fg;font.pixelSize:18;font.bold:true}Text{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;text:qsTr("Si desactivas la auto-descarga, las canciones nuevas no se descargarán al agregarse.\nLas ya descargadas se mantendrán.");color:w.muted;font.pixelSize:13;wrapMode:Text.WordWrap;lineHeight:1.4}RowLayout{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;Layout.bottomMargin:18;spacing:10;Item{Layout.fillWidth:true}Button{text:qsTr("Cancelar");flat:true;onClicked:confirmAutoDlDialog.close()}CenterButton{implicitHeight:38;implicitWidth:110;text:qsTr("Desactivar");highlighted:true;onClicked:{musicbox.setAutoDownload(confirmAutoDlDialog.sectionToDisable,false);confirmAutoDlDialog.close()} background:Rectangle{radius:19;color:parent.down?Mb.Theme.accentPressed:(parent.hovered?Mb.Theme.accentHover:w.accent)}}}}}
 AppDialog{id:statisticsDialog;Overlay.modal:Mb.ModalBackdrop{sourceItem:applicationContent}objectName:"statisticsDialog";anchors.centerIn:parent;width:Math.min(720,w.width-60);height:Math.min(740,w.height-50);modal:true;padding:24
  property bool showPlaylists:false
  property var data:musicbox.statistics
  property var rows:showPlaylists?data.playlists:data.songs
  function duration(ms){var seconds=Math.floor((ms||0)/1000);var minutes=Math.floor(seconds/60);return minutes>=60?Math.floor(minutes/60)+" h "+minutes%60+" min":(minutes>0?minutes+" min":seconds+" s")}
  background:Rectangle{radius:24;color:w.panel;border.width:1;border.color:w.line}
  contentItem:ColumnLayout{spacing:16
   RowLayout{Layout.fillWidth:true;ColumnLayout{Layout.fillWidth:true;spacing:4;Label{text:qsTr("Tu música en cifras");color:w.fg;font.pixelSize:26;font.bold:true}Label{text:qsTr("Cada reproducción cuenta");color:w.muted;font.pixelSize:13}}IconButton{iconSource:"icons/close.svg";onClicked:statisticsDialog.close()}}
   RowLayout{Layout.fillWidth:true;spacing:12
    Repeater{model:[{value:statisticsDialog.duration(statisticsDialog.data.ms),caption:qsTr("Tiempo escuchado")},{value:String(statisticsDialog.data.plays),caption:qsTr("Reproducciones")}]
     Rectangle{Layout.fillWidth:true;Layout.preferredHeight:100;radius:18;color:w.card;ColumnLayout{anchors.fill:parent;anchors.margins:18;spacing:5;Label{text:modelData.value;color:w.fg;font.pixelSize:26;font.bold:true}Label{text:modelData.caption;color:w.muted;font.pixelSize:12}}}}
   }
   Label{Layout.fillWidth:true;text:qsTr("El tiempo se mide desde esta actualización. Las reproducciones anteriores se conservan.");color:w.muted;font.pixelSize:12;wrapMode:Text.WordWrap}
   RowLayout{Layout.fillWidth:true;spacing:8
    Repeater{model:[qsTr("Canciones"),qsTr("Playlists")];CenterButton{Layout.fillWidth:true;text:modelData;onClicked:statisticsDialog.showPlaylists=index===1;background:Rectangle{radius:22;color:(index===1)===statisticsDialog.showPlaylists?w.fg:w.card}contentItem:Text{text:parent.text;horizontalAlignment:Text.AlignHCenter;verticalAlignment:Text.AlignVCenter;color:(index===1)===statisticsDialog.showPlaylists?w.panel:w.fg;font.pixelSize:14;font.bold:true}}}
   }
   Label{text:statisticsDialog.showPlaylists?qsTr("Tus playlists más escuchadas"):qsTr("Tus canciones más escuchadas");color:w.fg;font.pixelSize:18;font.bold:true}
   ListView{id:statisticsList;Layout.fillWidth:true;Layout.fillHeight:true;clip:true;spacing:10;model:statisticsDialog.rows;ScrollBar.vertical:SolidBar{}
    delegate:Rectangle{width:statisticsList.width;height:94;radius:18;color:w.card
     RowLayout{anchors.fill:parent;anchors.margins:14;spacing:14
      Label{text:String(index+1).padStart(2,"0");color:w.muted;font.pixelSize:12;font.bold:true;Layout.preferredWidth:22}
      Item{Layout.preferredWidth:60;Layout.preferredHeight:60
       Rectangle{anchors.fill:parent;radius:12;color:w.line}
       Image{id:statsCover;anchors.fill:parent;source:modelData.thumbnail||"";fillMode:Image.PreserveAspectCrop;asynchronous:true;visible:false}
       Rectangle{id:statsMask;anchors.fill:parent;radius:12;layer.enabled:true;visible:false}
       MultiEffect{anchors.fill:parent;source:statsCover;maskEnabled:true;maskSource:statsMask;visible:statsCover.status===Image.Ready}
       Icon{anchors.centerIn:parent;source:"icons/music.svg";size:24;visible:statsCover.status!==Image.Ready}}
      ColumnLayout{Layout.fillWidth:true;spacing:5
       Label{Layout.fillWidth:true;text:modelData.title||"";color:w.fg;font.pixelSize:14;font.bold:true;elide:Text.ElideRight}
       Label{Layout.fillWidth:true;text:(modelData.artist?modelData.artist+"  ·  ":"")+(modelData.plays||0)+" "+qsTr("reproducciones")+"  ·  "+statisticsDialog.duration(modelData.ms);color:w.muted;font.pixelSize:12;elide:Text.ElideRight}
       Rectangle{Layout.fillWidth:true;height:3;radius:2;color:w.line;Rectangle{height:3;radius:2;color:w.accent;width:parent.width*Math.max(.015,Math.min(1,(modelData.plays||0)/Math.max(1,statisticsDialog.rows.length?statisticsDialog.rows[0].plays:1)))}}
      }
     }
    }
    Label{anchors.centerIn:parent;visible:statisticsList.count===0;width:parent.width-30;horizontalAlignment:Text.AlignHCenter;wrapMode:Text.WordWrap;text:statisticsDialog.showPlaylists?qsTr("Escucha desde una playlist para ver aquí su actividad."):qsTr("Reproduce tu primera canción y empieza tu historia musical.");color:w.muted;font.pixelSize:14}
   }
  }
 }
 AppDialog{id:settingsDialog;objectName:"settingsDialog";Overlay.modal:Mb.ModalBackdrop{sourceItem:applicationContent}anchors.centerIn:parent;width:Math.min(540,w.width-60);height:Math.min(720,w.height-60);modal:true;padding:0;topPadding:0;bottomPadding:0;leftPadding:0;rightPadding:0
  enter:Transition{ParallelAnimation{NumberAnimation{property:"opacity";from:0;to:1;duration:200}NumberAnimation{property:"scale";from:.95;to:1;duration:280;easing.type:Easing.OutBack}}}
  exit:Transition{ParallelAnimation{NumberAnimation{property:"opacity";to:0;duration:140}NumberAnimation{property:"scale";to:.97;duration:140}}}
  background:Rectangle{radius:28;color:w.panel;border.width:1;border.color:w.line}
  onOpened:settingsScroll.contentItem.contentY=0
  contentItem:ColumnLayout{spacing:0
   RowLayout{Layout.fillWidth:true;Layout.margins:24;Layout.bottomMargin:12
    Heading{text:qsTr("Configuración")}
    Item{Layout.fillWidth:true}
    IconButton{iconSource:"icons/close.svg";onClicked:settingsDialog.close()}
   }
   ScrollView{id:settingsScroll;objectName:"settingsScroll";Layout.fillWidth:true;Layout.fillHeight:true;Layout.minimumHeight:0;clip:true;contentWidth:availableWidth;contentHeight:settingsColumn.implicitHeight
    ColumnLayout{id:settingsColumn;objectName:"settingsColumn";x:24;width:settingsScroll.availableWidth-48;height:implicitHeight;spacing:12
     Rectangle{objectName:"accountSettingsCard";Layout.fillWidth:true;Layout.preferredHeight:92;radius:22;color:w.card
      RowLayout{anchors.fill:parent;anchors.margins:18;spacing:16
       AccountAvatar {
        objectName: "settingsAccountAvatar"
        Layout.preferredWidth: 60
        Layout.preferredHeight: 60
        initialSize: 22
        initialColor: Mb.Theme.orange ? "#2A1300" : "#062038"
        gradient: Gradient {
         GradientStop { position: 0; color: Mb.Theme.cyan }
         GradientStop { position: 1; color: w.accent }
        }
       }
       ColumnLayout{Layout.fillWidth:true;spacing:2
        Label{Layout.fillWidth:true;text:musicbox.user.name||qsTr("Cuenta de Google");color:w.fg;font.bold:true;font.pixelSize:16;elide:Text.ElideRight}
        Label{Layout.fillWidth:true;text:musicbox.user.email||"";color:w.muted;font.pixelSize:12;elide:Text.ElideRight}
       }
      }
     }
     Label{Layout.topMargin:10;Layout.leftMargin:6;text:qsTr("APARIENCIA");color:w.muted;font.bold:true;font.pixelSize:12;font.letterSpacing:1.2}
     Rectangle{Layout.fillWidth:true;Layout.preferredHeight:appearanceContent.implicitHeight+36;radius:22;color:w.card
      ColumnLayout{id:appearanceContent;anchors.fill:parent;anchors.margins:18;spacing:16
       RowLayout{id:themeRow;Layout.fillWidth:true;spacing:14
        Rectangle{Layout.preferredWidth:40;Layout.preferredHeight:40;radius:20;color:Mb.Theme.accentSoft
         Icon{anchors.centerIn:parent;source:musicbox.darkMode?"icons/moon.svg":"icons/sun.svg";size:18;customColor:w.accent}}
        Label{Layout.fillWidth:true;text:qsTr("Tema oscuro");color:w.fg;font.bold:true;font.pixelSize:15}
        Switch{id:themeSwitch;checked:musicbox.darkMode;onToggled:musicbox.toggleTheme()
         Connections{target:musicbox;function onDarkModeChanged(){themeSwitch.checked=musicbox.darkMode}}}
       }
       Rectangle{Layout.fillWidth:true;Layout.preferredHeight:1;color:w.line;opacity:.6}
       ColumnLayout{Layout.fillWidth:true;spacing:10
        Label{text:qsTr("Color primario");color:w.fg;font.bold:true;font.pixelSize:15}
        RowLayout{Layout.fillWidth:true;spacing:8
         Repeater{model:[{key:"blue",title:qsTr("Azul")},{key:"orange",title:qsTr("Naranjo")}]
          delegate:Mb.Choice{objectName:"accentChoice_"+modelData.key;Layout.fillWidth:true;title:modelData.title;selected:musicbox.accentColor===modelData.key;onClicked:musicbox.setAccentColor(modelData.key)}
         }
        }
       }
       Rectangle{Layout.fillWidth:true;Layout.preferredHeight:1;color:w.line;opacity:.6}
       ColumnLayout{id:languageRow;Layout.fillWidth:true;spacing:10
        Label{text:qsTr("Idioma");color:w.fg;font.bold:true;font.pixelSize:15}
        Rectangle{Layout.fillWidth:true;Layout.preferredHeight:42;radius:21;color:w.panel;border.width:1;border.color:w.line
         Row{anchors.fill:parent;anchors.margins:3;spacing:0
          Repeater{model:[{k:"auto",t:qsTr("Automático")},{k:"es",t:"Español"},{k:"en",t:"English"}]
           delegate:Item{width:(parent.width)/3;height:parent.height
            Rectangle{anchors.fill:parent;radius:18;color:musicbox.language===modelData.k?w.accent:(langHover.containsMouse?(musicbox.darkMode?Mb.Theme.adaptiveColor("#24262C"):Mb.Theme.adaptiveColor("#E9EEF5")):"transparent");Behavior on color{ColorAnimation{duration:140}}}
            Label{anchors.centerIn:parent;text:modelData.t;color:musicbox.language===modelData.k?Mb.Theme.accentText:w.fg;font.pixelSize:12;font.bold:musicbox.language===modelData.k}
            MouseArea{id:langHover;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:musicbox.setLanguage(modelData.k)}
           }
          }
         }
        }
       }
      }
     }
     Label{Layout.topMargin:10;Layout.leftMargin:6;text:qsTr("REPRODUCCIÓN");color:w.muted;font.bold:true;font.pixelSize:12;font.letterSpacing:1.2}
     Rectangle{Layout.fillWidth:true;objectName:"playbackSettingsCard";Layout.preferredHeight:playbackSettingsContent.implicitHeight+36;radius:22;color:w.card
      ColumnLayout{id:playbackSettingsContent;anchors.fill:parent;anchors.margins:18;spacing:10
       RowLayout{Layout.fillWidth:true;Label{Layout.fillWidth:true;text:qsTr("Reproducción automática");color:w.fg;wrapMode:Text.WordWrap}Switch{checked:musicbox.autoplay;onToggled:musicbox.setAutoplay(checked)}}
       RowLayout{Layout.fillWidth:true;Label{Layout.fillWidth:true;text:qsTr("Transiciones suaves");color:w.fg;font.bold:true}Switch{checked:musicbox.crossfadeSeconds>0;onToggled:musicbox.setCrossfadeEnabled(checked)}}
       RowLayout{Layout.fillWidth:true;Slider{Layout.fillWidth:true;enabled:musicbox.crossfadeSeconds>0;from:1;to:12;stepSize:1;value:Math.max(1,musicbox.crossfadeSeconds);onMoved:musicbox.setCrossfadeSeconds(value)}Label{text:musicbox.crossfadeSeconds+" s";color:w.muted}}
       RowLayout{Layout.fillWidth:true;enabled:musicbox.crossfadeSeconds>0;Label{Layout.fillWidth:true;text:qsTr("Mostrar el crossfade en la barra de progreso");color:w.fg;wrapMode:Text.WordWrap}Switch{checked:musicbox.crossfadeBar;onToggled:musicbox.setCrossfadeBar(checked)}}
      }
     }
     Label{Layout.topMargin:10;Layout.leftMargin:6;text:qsTr("DESCARGAS");color:w.muted;font.bold:true;font.pixelSize:12;font.letterSpacing:1.2}
     Rectangle{objectName:"downloadSettingsCard";Layout.fillWidth:true;Layout.preferredHeight:downloadSettingsContent.implicitHeight+36;radius:22;color:w.card
      RowLayout{id:downloadSettingsContent;anchors.fill:parent;anchors.margins:18;spacing:14
       ColumnLayout{Layout.fillWidth:true;Label{text:qsTr("Formato");color:w.fg;font.bold:true}ComboBox{Layout.fillWidth:true;Accessible.name:qsTr("Formato de descarga");model:["MP3","MP4"];currentIndex:model.indexOf(musicbox.downloadPrefs.autoFormat);onActivated:musicbox.setDownloadPref("autoFormat",currentText)}}
       ColumnLayout{Layout.fillWidth:true;Label{text:qsTr("Calidad");color:w.fg;font.bold:true}ComboBox{Layout.fillWidth:true;Accessible.name:qsTr("Calidad");model:musicbox.downloadPrefs.autoFormat==="MP4"?["360p","480p","720p","1080p"]:["128 kbps","192 kbps","256 kbps","320 kbps"];currentIndex:model.indexOf(musicbox.downloadPrefs[musicbox.downloadPrefs.autoFormat==="MP4"?"quality_mp4":"quality_mp3"]);onActivated:musicbox.setDownloadPref(musicbox.downloadPrefs.autoFormat==="MP4"?"quality_mp4":"quality_mp3",currentText)}}
      }
     }
     RowLayout{Layout.fillWidth:true;Layout.topMargin:10;Layout.leftMargin:6
      Label{Layout.fillWidth:true;text:qsTr("CARPETAS DE MÚSICA");color:w.muted;font.bold:true;font.pixelSize:12;font.letterSpacing:1.2}
      Label{text:qsTr("Restablecer");color:resetHover.containsMouse?w.accent:w.muted;font.pixelSize:11;Behavior on color{ColorAnimation{duration:120}}
       MouseArea{id:resetHover;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:musicbox.resetLibraryFolders()}}
     }
     Repeater{model:musicbox.libraryFolders
      delegate:Rectangle{Layout.fillWidth:true;Layout.preferredHeight:60;radius:20;color:w.card
       RowLayout{anchors.fill:parent;anchors.leftMargin:16;anchors.rightMargin:8;spacing:12
        Rectangle{Layout.preferredWidth:36;Layout.preferredHeight:36;radius:18;color:Mb.Theme.accentSoft
         Icon{anchors.centerIn:parent;source:"icons/music.svg";size:16;customColor:w.accent}}
        ColumnLayout{Layout.fillWidth:true;spacing:1
         Label{Layout.fillWidth:true;text:modelData.name;color:w.fg;font.bold:true;font.pixelSize:14;elide:Text.ElideRight}
         Label{Layout.fillWidth:true;text:modelData.exists?modelData.path:qsTr("Esta carpeta ya no existe");color:modelData.exists?w.muted:"#FF453A";font.pixelSize:11;elide:Text.ElideMiddle}
        }
        IconButton{iconSource:"icons/close.svg";iconSize:14;onClicked:musicbox.removeLibraryFolder(modelData.path)}
       }
      }
     }
     Rectangle{Layout.fillWidth:true;Layout.preferredHeight:46;radius:23;color:addFolderHover.containsMouse?(musicbox.darkMode?Mb.Theme.adaptiveColor("#24262C"):Mb.Theme.adaptiveColor("#E9EEF5")):"transparent";border.width:1;border.color:addFolderHover.containsMouse?w.accent:w.line;Behavior on color{ColorAnimation{duration:130}}Behavior on border.color{ColorAnimation{duration:130}}
      Label{anchors.centerIn:parent;text:"+ "+qsTr("Agregar carpeta");color:w.accent;font.bold:true;font.pixelSize:13}
      MouseArea{id:addFolderHover;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:musicbox.addLibraryFolder()}}
     Label{Layout.fillWidth:true;Layout.leftMargin:6;Layout.rightMargin:6;text:qsTr("Cada dispositivo tiene sus propias carpetas; no se sincronizan.");color:w.muted;font.pixelSize:11;wrapMode:Text.WordWrap}
     Label{Layout.topMargin:10;Layout.leftMargin:6;text:qsTr("ESTADÍSTICAS");color:w.muted;font.bold:true;font.pixelSize:12;font.letterSpacing:1.2}
     Rectangle{Layout.fillWidth:true;Layout.preferredHeight:statsColumn.implicitHeight+36;radius:22;color:w.card
      ColumnLayout{id:statsColumn;anchors.fill:parent;anchors.margins:18;spacing:4
       Label{text:qsTr("Ver mis estadísticas")+"  ›";color:w.fg;font.bold:true;font.pixelSize:18}
       Label{Layout.fillWidth:true;text:qsTr("{n} clics en {m} canciones").replace("{n}",musicbox.totalClicks).replace("{m}",musicbox.playedSongs);color:w.muted;font.pixelSize:13;wrapMode:Text.WordWrap}
      }
      MouseArea{anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:statisticsDialog.open()}
     }
     Label{Layout.topMargin:10;Layout.leftMargin:6;text:qsTr("DISPOSITIVOS CONECTADOS");color:w.muted;font.bold:true;font.pixelSize:12;font.letterSpacing:1.2}
     Repeater{model:musicbox.devices
      delegate:Rectangle{id:deviceCard;Layout.fillWidth:true;Layout.preferredHeight:modelData.current?72:112;radius:22;color:w.card;border.width:modelData.current?1:0;border.color:w.accent;opacity:0
       Component.onCompleted:opacity=1
       Behavior on opacity{NumberAnimation{duration:260;easing.type:Easing.OutCubic}}
       Behavior on Layout.preferredHeight{NumberAnimation{duration:200;easing.type:Easing.OutCubic}}
       ColumnLayout{anchors.fill:parent;anchors.margins:16;spacing:4
        RowLayout{Layout.fillWidth:true;spacing:10
         Label{Layout.fillWidth:true;text:modelData.name||qsTr("Dispositivo");color:w.fg;font.bold:true;font.pixelSize:15;elide:Text.ElideRight}
         Rectangle{Layout.preferredWidth:platformLabel.implicitWidth+20;Layout.preferredHeight:24;radius:12;color:musicbox.darkMode?Mb.Theme.adaptiveColor("#2B2D33"):Mb.Theme.adaptiveColor("#DDE3EC")
          Label{id:platformLabel;anchors.centerIn:parent;text:modelData.platform||"";color:w.muted;font.pixelSize:11;font.bold:true}}
        }
        Label{Layout.fillWidth:true;text:(modelData.current?qsTr("Este dispositivo")+" · ":"")+modelData.lastSeenText;color:modelData.current?w.accent:w.muted;font.pixelSize:12;elide:Text.ElideRight}
        Item{Layout.fillHeight:true;visible:!modelData.current}
        Rectangle{visible:!modelData.current;Layout.alignment:Qt.AlignRight;Layout.preferredWidth:disconnectLabel.implicitWidth+28;Layout.preferredHeight:32;radius:16;color:disconnectHover.containsMouse?"#26FF453A":"transparent";border.width:1;border.color:"#66FF453A";Behavior on color{ColorAnimation{duration:130}}
         Label{id:disconnectLabel;anchors.centerIn:parent;text:qsTr("Desconectar");color:"#FF453A";font.bold:true;font.pixelSize:12}
         MouseArea{id:disconnectHover;anchors.fill:parent;hoverEnabled:true;cursorShape:Qt.PointingHandCursor;onClicked:{disconnectDialog.targetId=modelData.id;disconnectDialog.targetName=modelData.name||qsTr("Dispositivo");disconnectDialog.open()}}}
       }
      }
     }
     Label{visible:musicbox.devices.length===0;Layout.alignment:Qt.AlignHCenter;text:qsTr("Todavía no hay dispositivos registrados");color:w.muted}
     Label{Layout.topMargin:10;Layout.leftMargin:6;text:qsTr("ACERCA DE");color:w.muted;font.bold:true;font.pixelSize:12;font.letterSpacing:1.2}
     Rectangle{Layout.fillWidth:true;Layout.preferredHeight:aboutColumn.implicitHeight+36;radius:22;color:w.card
      Behavior on Layout.preferredHeight{NumberAnimation{duration:200;easing.type:Easing.OutCubic}}
      ColumnLayout{id:aboutColumn;anchors.fill:parent;anchors.margins:18;spacing:10
       RowLayout{Layout.fillWidth:true;spacing:10
        ColumnLayout{Layout.fillWidth:true;spacing:2
         Label{text:"MusicBox";color:w.fg;font.bold:true;font.pixelSize:20}
         Label{text:qsTr("Versión")+" "+musicbox.appVersion;color:w.muted;font.pixelSize:13}
        }
        Rectangle{id:aboutBadge;readonly property string kind:musicbox.updateCheck;visible:kind==="uptodate"||kind==="available";Layout.preferredWidth:aboutBadgeLabel.implicitWidth+24;Layout.preferredHeight:26;radius:13
         color:kind==="available"?w.accent:(musicbox.darkMode?"#10301F":"#DDF5E6");scale:visible?1:0.6;opacity:visible?1:0
         Behavior on scale{NumberAnimation{duration:260;easing.type:Easing.OutBack}}Behavior on opacity{NumberAnimation{duration:200}}Behavior on color{ColorAnimation{duration:180}}
         Label{id:aboutBadgeLabel;anchors.centerIn:parent;text:aboutBadge.kind==="available"?qsTr("Nueva"):qsTr("Al día");color:aboutBadge.kind==="available"?"white":"#30D158";font.bold:true;font.pixelSize:12}}
       }
       Mb.SmoothProgress{Layout.fillWidth:true;Layout.preferredHeight:4;visible:musicbox.updateCheck==="checking";indeterminate:true}
       Label{id:aboutStatus;Layout.fillWidth:true;wrapMode:Text.WordWrap;color:musicbox.updateCheck==="failed"?"#FF453A":w.muted;font.pixelSize:13
        text:{var k=musicbox.updateCheck;if(k==="checking")return qsTr("Buscando actualizaciones…");if(k==="uptodate")return qsTr("Estás al día. Tienes la última versión de MusicBox.");if(k==="available")return qsTr("Hay una versión nueva. Toca para ver las novedades.");if(k==="failed")return qsTr("No se pudo comprobar. Revisa tu conexión e inténtalo de nuevo.");return qsTr("Toca el botón para ver si hay una versión nueva.")}
        Behavior on text{SequentialAnimation{NumberAnimation{target:aboutStatus;property:"opacity";to:0;duration:90}PropertyAction{}NumberAnimation{target:aboutStatus;property:"opacity";to:1;duration:180}}}}
       CenterButton{Layout.fillWidth:true;implicitHeight:46;enabled:musicbox.updateCheck!=="checking";text:{var k=musicbox.updateCheck;return k==="checking"?qsTr("Buscando…"):(k==="available"?qsTr("Ver novedades y actualizar"):(k==="uptodate"?qsTr("Volver a buscar"):(k==="failed"?qsTr("Reintentar"):qsTr("Buscar actualizaciones"))))}
        highlighted:musicbox.updateCheck==="available";onClicked:{if(musicbox.updateCheck==="available"){settingsDialog.close()}musicbox.checkUpdatesNow()}}
      }
     }
     Item{Layout.preferredHeight:4}
    }
   }
   CenterButton{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;Layout.topMargin:12;Layout.bottomMargin:22;implicitHeight:48;text:qsTr("Cerrar sesión");highlighted:true;highlightedTextColor:"white";onClicked:{settingsDialog.close();logoutDialog.open()}background:Rectangle{radius:24;color:parent.down?"#C9342B":(parent.hovered?"#FF453A":"#E0382E");Behavior on color{ColorAnimation{duration:120}}}}
  }
 }
 AppDialog{id:disconnectDialog;Overlay.modal:Mb.ModalBackdrop{sourceItem:applicationContent}property string targetId:"";property string targetName:"";anchors.centerIn:parent;width:390;modal:true;padding:0;topPadding:0;bottomPadding:0;leftPadding:0;rightPadding:0;background:Rectangle{radius:22;color:w.panel;border.width:1;border.color:w.line}
  contentItem:ColumnLayout{spacing:14
   Item{height:8}
   Text{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;text:qsTr("¿Desconectar este dispositivo?");color:w.fg;font.pixelSize:18;font.bold:true;wrapMode:Text.WordWrap}
   Text{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;text:qsTr("Se cerrará la sesión guardada en ")+disconnectDialog.targetName+qsTr(". Tendrá que volver a iniciar sesión.");color:w.muted;font.pixelSize:13;wrapMode:Text.WordWrap;lineHeight:1.4}
   RowLayout{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;Layout.bottomMargin:18;spacing:10
    Item{Layout.fillWidth:true}
    Button{text:qsTr("Cancelar");flat:true;onClicked:disconnectDialog.close()}
    CenterButton{implicitHeight:38;implicitWidth:124;text:qsTr("Desconectar");highlighted:true;onClicked:{musicbox.disconnectDevice(disconnectDialog.targetId);disconnectDialog.close()}background:Rectangle{radius:19;color:parent.down?"#C9342B":(parent.hovered?"#FF453A":"#E0382E")}}
   }
  }
 }
 AppDialog{id:logoutDialog;Overlay.modal:Mb.ModalBackdrop{sourceItem:applicationContent}anchors.centerIn:parent;width:370;modal:true;padding:0;topPadding:0;bottomPadding:0;leftPadding:0;rightPadding:0;background:Rectangle{radius:20;color:w.panel;border.width:1;border.color:w.line}contentItem:ColumnLayout{spacing:14;Item{height:8}Text{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;text:qsTr("Cerrar sesión");color:w.fg;font.pixelSize:18;font.bold:true}Text{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;text:qsTr("¿Seguro que deseas cerrar sesión?\nTus descargas se mantendrán en este dispositivo.");color:w.muted;font.pixelSize:13;wrapMode:Text.WordWrap;lineHeight:1.4}RowLayout{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;Layout.bottomMargin:18;spacing:10;Item{Layout.fillWidth:true}Button{text:qsTr("Cancelar");flat:true;onClicked:logoutDialog.close()}CenterButton{implicitHeight:38;implicitWidth:124;text:qsTr("Cerrar sesión");highlighted:true;highlightedTextColor:"white";onClicked:{logoutDialog.close();musicbox.signOut()} background:Rectangle{radius:19;color:parent.down?"#C9342B":(parent.hovered?"#FF453A":"#E0382E")}}}}}
 Mb.ImportLinkDialog{id:importLinkDialog;backdropSource:applicationContent;objectName:"importLinkDialog"}
 Mb.AlternativesDialog{id:alternativesDialog;backdropSource:applicationContent;onSaveRequested:function(track){addToPlaylistDialog.openFor(track)}}
  Mb.RelatedDialog{id:relatedDialog;backdropSource:applicationContent;onSaveRequested:function(track){addToPlaylistDialog.openFor(track)};onInfoRequested:function(track){trackInfoDialog.openFor(track)}}
 Connections{target:musicbox;function onPlaylistLinkDetected(url){importLinkDialog.openFor(url)}}
 AppDialog{id:newPlaylistDialog;Overlay.modal:Mb.ModalBackdrop{sourceItem:applicationContent}anchors.centerIn:parent;width:370;modal:true;padding:0;topPadding:0;bottomPadding:0;leftPadding:0;rightPadding:0;background:Rectangle{radius:20;color:w.panel;border.width:1;border.color:w.line}contentItem:ColumnLayout{spacing:14;Item{height:8}Text{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;text:qsTr("Nueva playlist");color:w.fg;font.pixelSize:18;font.bold:true}CenterField{id:newPlaylistInput;Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;placeholderText:qsTr("Nombre de la playlist");onAccepted:{if(text.trim().length>0){musicbox.createPlaylist(text.trim());clear();newPlaylistDialog.close();}}}RowLayout{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;Layout.bottomMargin:18;spacing:10;Item{Layout.fillWidth:true}Button{text:qsTr("Cancelar");flat:true;onClicked:{newPlaylistInput.clear();newPlaylistDialog.close()}}CenterButton{implicitHeight:38;implicitWidth:100;text:qsTr("Crear");highlighted:true;onClicked:{if(newPlaylistInput.text.trim().length>0){musicbox.createPlaylist(newPlaylistInput.text.trim());newPlaylistInput.clear();newPlaylistDialog.close();}} background:Rectangle{radius:19;color:parent.down?Mb.Theme.accentPressed:(parent.hovered?Mb.Theme.accentHover:w.accent)}}}}}
 Mb.TrackInfoDialog{id:trackInfoDialog;backdropSource:applicationContent;objectName:"trackInfoDialog"}
 Mb.PlaylistPicker {
  id:addToPlaylistDialog
  objectName:"addToPlaylistDialog"
  backdropSource:applicationContent
  playlists:musicbox.playlists
  onCreateRequested:{close();newPlaylistDialog.open()}
  onPlaylistChosen:function(name){
   if(movingTrack){
    if(musicbox.moveTrackToPlaylist(sourcePlaylist,name,targetTrack))close()
    else failureText=qsTr("No se pudo mover la canción.")
   }else{
    var track=targetTrack
    close()
    musicbox.addTrackToPlaylist(name,track)
   }
  }
 }
 AppDialog{id:deleteTrackDialog;Overlay.modal:Mb.ModalBackdrop{sourceItem:applicationContent}property var targetTrack:({});anchors.centerIn:parent;width:400;modal:true;padding:0;topPadding:0;bottomPadding:0;leftPadding:0;rightPadding:0;background:Rectangle{radius:20;color:w.panel;border.width:1;border.color:w.line}contentItem:ColumnLayout{spacing:14;Item{height:8}Text{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;text:qsTr("Eliminar canción");color:w.fg;font.pixelSize:18;font.bold:true}Text{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;text:(deleteTrackDialog.targetTrack.title||"")+"\n\n"+qsTr("Se moverá el archivo a la Papelera de reciclaje y se quitará de tus playlists.");color:w.muted;font.pixelSize:13;wrapMode:Text.WordWrap;lineHeight:1.4}RowLayout{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;Layout.bottomMargin:18;spacing:10;Item{Layout.fillWidth:true}Button{text:qsTr("Cancelar");flat:true;onClicked:deleteTrackDialog.close()}CenterButton{implicitHeight:38;implicitWidth:110;text:qsTr("Eliminar");highlighted:true;onClicked:{musicbox.deleteTrack(deleteTrackDialog.targetTrack);deleteTrackDialog.close()} background:Rectangle{radius:19;color:parent.down?"#C9342B":(parent.hovered?"#FF453A":"#E0382E")}}}}}
 AppDialog{id:playlistSettingsDialog;Overlay.modal:Mb.ModalBackdrop{sourceItem:applicationContent}property string targetPlaylist:"";property string targetDescription:"";property bool targetAuto:false;property bool targetIsFavorites:false;function openFor(data){targetPlaylist=data.name;targetDescription=data.description||"";targetAuto=data.autoDownload||false;targetIsFavorites=data.isFavorites||false;playlistNameField.text=targetPlaylist;playlistDescriptionField.text=targetDescription;playlistAutoSwitch.checked=targetAuto;playlistPinSwitch.checked=!!data.pinned;open()}anchors.centerIn:parent;width:430;modal:true;padding:0;topPadding:0;bottomPadding:0;leftPadding:0;rightPadding:0;background:Rectangle{radius:20;color:w.panel;border.width:1;border.color:w.line}contentItem:ColumnLayout{spacing:14;Item{height:8}Text{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;text:qsTr("Configurar playlist");color:w.fg;font.pixelSize:18;font.bold:true}CenterField{id:playlistNameField;Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;enabled:!playlistSettingsDialog.targetIsFavorites;placeholderText:qsTr("Nombre")}CenterField{id:playlistDescriptionField;Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;placeholderText:"Descripción (opcional)"}RowLayout{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;Label{Layout.fillWidth:true;text:qsTr("Fijar en Inicio");color:w.fg;font.pixelSize:13}Switch{id:playlistPinSwitch;objectName:"playlistPinSwitch"}}RowLayout{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;Label{Layout.fillWidth:true;text:qsTr("Descargar canciones nuevas");color:w.fg;font.pixelSize:13}Switch{id:playlistAutoSwitch}}RowLayout{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;Layout.bottomMargin:18;spacing:10;Button{visible:!playlistSettingsDialog.targetIsFavorites;text:qsTr("Eliminar");flat:true;Material.foreground:"#FF453A";onClicked:{playlistSettingsDialog.close();deletePlaylistDialog.targetPlaylist=playlistSettingsDialog.targetPlaylist;deletePlaylistDialog.open()}}Item{Layout.fillWidth:true}Button{text:qsTr("Cancelar");flat:true;onClicked:playlistSettingsDialog.close()}CenterButton{implicitHeight:38;implicitWidth:100;text:qsTr("Guardar");highlighted:true;onClicked:{var updated=playlistNameField.text.trim();if(!updated.length)return;musicbox.setAutoDownload("playlist:"+playlistSettingsDialog.targetPlaylist,playlistAutoSwitch.checked);musicbox.setPlaylistPinned(playlistSettingsDialog.targetPlaylist,playlistPinSwitch.checked);musicbox.updatePlaylistDetails(playlistSettingsDialog.targetPlaylist,updated,playlistDescriptionField.text.trim());playlistSettingsDialog.close()}}}}}
 AppDialog{id:deletePlaylistDialog;Overlay.modal:Mb.ModalBackdrop{sourceItem:applicationContent}property string targetPlaylist:"";anchors.centerIn:parent;width:370;modal:true;padding:0;topPadding:0;bottomPadding:0;leftPadding:0;rightPadding:0;background:Rectangle{radius:20;color:w.panel;border.width:1;border.color:w.line}contentItem:ColumnLayout{spacing:14;Item{height:8}Text{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;text:qsTr("Eliminar playlist");color:w.fg;font.pixelSize:18;font.bold:true}Text{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;text:qsTr("¿Seguro que deseas eliminar la playlist \"") + deletePlaylistDialog.targetPlaylist + qsTr("\"?\nLas canciones descargadas se mantendrán.");color:w.muted;font.pixelSize:13;wrapMode:Text.WordWrap;lineHeight:1.4}RowLayout{Layout.fillWidth:true;Layout.leftMargin:24;Layout.rightMargin:24;Layout.bottomMargin:18;spacing:10;Item{Layout.fillWidth:true}Button{text:qsTr("Cancelar");flat:true;onClicked:deletePlaylistDialog.close()}CenterButton{implicitHeight:38;implicitWidth:110;text:qsTr("Eliminar");highlighted:true;onClicked:{musicbox.deletePlaylist(deletePlaylistDialog.targetPlaylist);deletePlaylistDialog.close()} background:Rectangle{radius:19;color:parent.down?"#C9342B":(parent.hovered?"#FF453A":"#E0382E")}}}}}
 Rectangle{id:toast;property var info:musicbox.notice;property bool shown:!!info.text;z:960;anchors.horizontalCenter:parent.horizontalCenter;anchors.bottom:parent.bottom;anchors.bottomMargin:shown?118:96;width:Math.min(520,parent.width-48);height:toastRow.implicitHeight+28;radius:18;opacity:shown?1:0;visible:opacity>0;
  gradient:Gradient{GradientStop{position:0;color:musicbox.darkMode?Mb.Theme.adaptiveColor("#1B2230"):"#FFFFFF"}GradientStop{position:1;color:musicbox.darkMode?Mb.Theme.adaptiveColor("#10141C"):Mb.Theme.adaptiveColor("#EEF3FA")}}border.width:1;border.color:Mb.Theme.adaptiveColor("#6650E9FF")
  Behavior on opacity{NumberAnimation{duration:220;easing.type:Easing.OutCubic}}Behavior on anchors.bottomMargin{NumberAnimation{duration:260;easing.type:Easing.OutCubic}}
  MouseArea{id:toastHover;anchors.fill:parent;hoverEnabled:true;acceptedButtons:Qt.NoButton;onContainsMouseChanged:musicbox.holdNotice(containsMouse&&toast.shown)}
  RowLayout{id:toastRow;anchors.fill:parent;anchors.margins:14;anchors.leftMargin:16;spacing:12
   Rectangle{Layout.alignment:Qt.AlignTop;Layout.preferredWidth:8;Layout.preferredHeight:8;Layout.topMargin:6;radius:4;color:Mb.Theme.cyan}
   Label{Layout.fillWidth:true;text:toast.info.text||"";color:w.fg;font.pixelSize:13;wrapMode:Text.WordWrap;maximumLineCount:4;elide:Text.ElideRight;lineHeight:1.2}
   Button{visible:!!toast.info.retry;flat:true;text:qsTr("REINTENTAR");font.pixelSize:11;font.bold:true;font.letterSpacing:.8;Material.foreground:Mb.Theme.cyan;onClicked:musicbox.retryNotice()}
   IconButton{iconSource:"icons/close.svg";iconSize:14;implicitWidth:28;implicitHeight:28;onClicked:musicbox.dismissNotice()}
  }
 }
 Popup{id:updateSheet;Overlay.modal:Mb.ModalBackdrop{sourceItem:applicationContent}parent:Overlay.overlay;anchors.centerIn:parent;width:Math.min(460,w.width-48);modal:true;padding:0;closePolicy:musicbox.updateState==="downloading"||musicbox.updateState==="installing"?Popup.NoAutoClose:Popup.CloseOnEscape
  property bool wanted:musicbox.updateState!=="idle"&&!w.splashVisible&&musicbox.authenticated
  property bool detailed:false
  function headline(text){var i=text.indexOf(". ");var t=text;if(i>0&&i<32){var rest=text.substring(i+2).trim();var n=rest.indexOf(". ");if(n>0)rest=rest.substring(0,n+1);t=text.substring(0,i)+" — "+rest}else if(i>0){t=text.substring(0,i+1)}if(t.length>120){var k=Math.max(t.lastIndexOf(", ",126),t.lastIndexOf("; ",126));if(k>40){t=t.substring(0,k).replace(/[,;:\s]+$/,"")+"."}else{var c=t.lastIndexOf(" ",118);t=t.substring(0,c>40?c:118).replace(/[,;:\s]+$/,"")+"…"}}return t}
  property var allNotes:musicbox.update.notes||[]
  property var briefNotes:{var r=[];for(var i=0;i<allNotes.length&&i<4;i++)r.push(headline(allNotes[i]));return r}
  property bool hasMore:{if(allNotes.length>briefNotes.length)return true;for(var i=0;i<briefNotes.length;i++)if(briefNotes[i]!==allNotes[i])return true;return false}
  onOpened:detailed=false
  onWantedChanged:{if(wanted)open();else close()}
  Component.onCompleted:{if(wanted)open()}
  onClosed:{if(musicbox.updateState==="available"||musicbox.updateState==="error")musicbox.dismissUpdate()}
  enter:Transition{ParallelAnimation{NumberAnimation{property:"opacity";from:0;to:1;duration:220}NumberAnimation{property:"scale";from:.94;to:1;duration:300;easing.type:Easing.OutBack}}}
  exit:Transition{ParallelAnimation{NumberAnimation{property:"opacity";to:0;duration:160}NumberAnimation{property:"scale";to:.97;duration:160}}}
  background:Rectangle{radius:24;color:w.panel;border.width:1;border.color:Mb.Theme.adaptiveColor("#5550E9FF")}
  contentItem:ColumnLayout{spacing:0;implicitWidth:updateSheet.width
   Item{Layout.fillWidth:true;Layout.preferredHeight:132
    Rectangle{anchors.fill:parent;radius:24;gradient:Gradient{GradientStop{position:0;color:musicbox.darkMode?Mb.Theme.adaptiveColor("#16324A"):Mb.Theme.adaptiveColor("#D6EEFF")}GradientStop{position:1;color:"transparent"}}}
    BrandMark{anchors.centerIn:parent;width:76;height:76;animated:updateSheet.opened}
   }
   ColumnLayout{Layout.fillWidth:true;Layout.margins:24;Layout.topMargin:6;spacing:12
    Label{Layout.fillWidth:true;horizontalAlignment:Text.AlignHCenter;wrapMode:Text.WordWrap;text:musicbox.updateState==="installing"?qsTr("Instalando actualización…"):qsTr("Nueva versión disponible");color:w.fg;font.pixelSize:21;font.bold:true}
    Label{Layout.fillWidth:true;horizontalAlignment:Text.AlignHCenter;wrapMode:Text.WordWrap;text:"MusicBox "+(musicbox.update.version||"")+qsTr("  ·  tienes la ")+musicbox.appVersion;color:w.muted;font.pixelSize:12}
    Label{visible:musicbox.updateState==="available"||musicbox.updateState==="error";text:qsTr("NOVEDADES");color:Mb.Theme.cyan;font.pixelSize:11;font.bold:true;font.letterSpacing:1.4;Layout.topMargin:6}
    ScrollView{id:notesScroll;visible:musicbox.updateState==="available"||musicbox.updateState==="error";Layout.fillWidth:true;Layout.preferredHeight:Math.min(updateSheet.detailed?260:190,notesCol.implicitHeight);clip:true;contentWidth:availableWidth
     Behavior on Layout.preferredHeight{NumberAnimation{duration:200;easing.type:Easing.OutCubic}}
     Column{id:notesCol;width:parent.width;spacing:8
      Repeater{model:updateSheet.detailed?updateSheet.allNotes:updateSheet.briefNotes
       delegate:Row{width:notesCol.width;spacing:10;Rectangle{width:6;height:6;radius:3;y:7;color:w.accent}Label{width:parent.width-16;text:modelData;color:w.fg;font.pixelSize:13;wrapMode:Text.WordWrap;lineHeight:1.15}}}
      Label{visible:updateSheet.allNotes.length===0;width:parent.width;text:qsTr("Mejoras de rendimiento y correcciones.");color:w.muted;font.pixelSize:13}
     }
    }
    Label{visible:(musicbox.updateState==="available"||musicbox.updateState==="error")&&updateSheet.hasMore;text:updateSheet.detailed?qsTr("Ver menos"):qsTr("Ver detalles");color:Mb.Theme.cyan;font.pixelSize:12;font.bold:true
     MouseArea{anchors.fill:parent;anchors.margins:-6;cursorShape:Qt.PointingHandCursor;onClicked:{updateSheet.detailed=!updateSheet.detailed;notesScroll.ScrollBar.vertical.position=0}}}
    Item{visible:musicbox.updateState==="downloading"||musicbox.updateState==="installing";Layout.fillWidth:true;Layout.preferredHeight:34
     ProgressBar{anchors.left:parent.left;anchors.right:parent.right;anchors.top:parent.top;value:musicbox.updateProgress;indeterminate:musicbox.updateState==="installing"}
     Label{anchors.horizontalCenter:parent.horizontalCenter;anchors.bottom:parent.bottom;text:musicbox.updateState==="installing"?qsTr("MusicBox se reiniciará solo"):Math.round(musicbox.updateProgress*100)+" %";color:w.muted;font.pixelSize:11}
    }
    Label{visible:musicbox.updateState==="error";Layout.fillWidth:true;text:musicbox.updateError;color:"#FF6B61";font.pixelSize:12;wrapMode:Text.WordWrap}
    RowLayout{Layout.fillWidth:true;Layout.topMargin:6;spacing:8;visible:musicbox.updateState!=="installing"
     Button{flat:true;text:musicbox.updateState==="downloading"?qsTr("Cancelar"):qsTr("Más tarde");onClicked:{updateSheet.close();if(musicbox.updateState==="downloading")musicbox.dismissUpdate()}}
     Button{flat:true;visible:musicbox.updateState==="available";text:qsTr("Omitir");Material.foreground:w.muted;onClicked:musicbox.skipUpdate()}
     Item{Layout.fillWidth:true}
     Button{visible:musicbox.updateState!=="downloading";highlighted:true;text:musicbox.updateState==="error"?qsTr("Reintentar"):qsTr("Actualizar ahora");onClicked:musicbox.installUpdate()}
    }
   }
  }
 }
 Rectangle{id:login;z:900;anchors.fill:parent;visible:!musicbox.authenticated;color:musicbox.darkMode?Mb.Theme.adaptiveColor("#0E1116"):"#F7F9FC"
  readonly property bool wideLogin: w.width >= 740
  property bool narrowQrOpen: false
  readonly property bool qrNeeded:visible&&(wideLogin||narrowQrOpen)&&musicbox.cloudConfigured&&!musicbox.authBusy&&musicbox.linkState===""
  onQrNeededChanged:if(qrNeeded)Qt.callLater(login.ensureQr)
  function ensureQr(){if(qrNeeded)musicbox.startLinkLogin()}
  function formatQrTimer(sec){var s=Math.max(0,sec);var m=Math.floor(s/60);var r=s%60;return m+":"+(r<10?"0":"")+r}
  onVisibleChanged:if(!visible)narrowQrOpen=false
  onWideLoginChanged:if(wideLogin)narrowQrOpen=false
  Component.onCompleted:Qt.callLater(login.ensureQr)
  RowLayout{anchors.centerIn:parent;spacing:48
   Column{Layout.alignment:Qt.AlignVCenter;width:348;spacing:18;visible:login.wideLogin||!login.narrowQrOpen
    BrandMark{anchors.horizontalCenter:parent.horizontalCenter;width:92;height:92;animated:true}
    Text{anchors.horizontalCenter:parent.horizontalCenter;text:qsTr("Tu música, en todos lados");color:w.fg;font.pixelSize:25;font.bold:true}
    Text{width:parent.width;text:qsTr("Inicia sesión para sincronizar tu biblioteca, favoritos, playlists y preferencias.");color:w.muted;font.pixelSize:13;horizontalAlignment:Text.AlignHCenter;wrapMode:Text.WordWrap;lineHeight:1.3}
    Button{id:googleLogin;anchors.horizontalCenter:parent.horizontalCenter;width:260;height:50;enabled:!musicbox.authBusy;hoverEnabled:true;onClicked:musicbox.signInGoogle();contentItem:Item{implicitWidth:loginRow.implicitWidth;implicitHeight:loginRow.implicitHeight;Row{id:loginRow;anchors.centerIn:parent;spacing:12;Image{objectName:"googleLogo";anchors.verticalCenter:parent.verticalCenter;width:20;height:20;source:"icons/google.svg";sourceSize.width:40;sourceSize.height:40;smooth:true}Text{anchors.verticalCenter:parent.verticalCenter;text:musicbox.authBusy?qsTr("Conectando…"):qsTr("Continuar con Google");color:w.fg;font.pixelSize:14;font.bold:true}}}background:Rectangle{radius:25;color:googleLogin.down?(musicbox.darkMode?Mb.Theme.adaptiveColor("#252A32"):Mb.Theme.adaptiveColor("#DCE6F3")):(googleLogin.hovered?(musicbox.darkMode?Mb.Theme.adaptiveColor("#20252D"):Mb.Theme.adaptiveColor("#E8F1FC")):w.panel);border.width:1;border.color:googleLogin.hovered?w.accent:(musicbox.darkMode?Mb.Theme.adaptiveColor("#343A45"):Mb.Theme.adaptiveColor("#D5DCE6"));Behavior on color{ColorAnimation{duration:140}}Behavior on border.color{ColorAnimation{duration:140}}}scale:down?.97:1;Behavior on scale{NumberAnimation{duration:100;easing.type:Easing.OutCubic}}}
    Button{id:qrLogin;anchors.horizontalCenter:parent.horizontalCenter;width:260;height:44;visible:!login.wideLogin&&!login.narrowQrOpen&&!musicbox.authBusy;hoverEnabled:true;enabled:musicbox.cloudConfigured;onClicked:login.narrowQrOpen=true;contentItem:Item{implicitWidth:qrRow.implicitWidth;implicitHeight:qrRow.implicitHeight;Row{id:qrRow;anchors.centerIn:parent;spacing:10;Image{anchors.verticalCenter:parent.verticalCenter;width:18;height:18;source:"icons/scan.svg";sourceSize.width:36;sourceSize.height:36;smooth:true}Text{anchors.verticalCenter:parent.verticalCenter;text:qsTr("Iniciar sesión con QR");color:w.muted;font.pixelSize:13;font.bold:true}}}background:Rectangle{radius:22;color:"transparent";border.width:1;border.color:qrLogin.hovered?w.accent:w.line;Behavior on border.color{ColorAnimation{duration:120}}}}
    BusyIndicator{anchors.horizontalCenter:parent.horizontalCenter;running:musicbox.authBusy;visible:running;width:28;height:28}
    Text{visible:musicbox.authError.length>0;width:parent.width;text:musicbox.authError;color:"#FF453A";font.pixelSize:11;horizontalAlignment:Text.AlignHCenter;wrapMode:Text.WordWrap}
    Text{width:parent.width;text:qsTr("Las descargas permanecen únicamente en este dispositivo.");color:w.muted;font.pixelSize:10;horizontalAlignment:Text.AlignHCenter}
   }
   Rectangle{visible:login.wideLogin;Layout.preferredWidth:1;Layout.preferredHeight:290;Layout.alignment:Qt.AlignVCenter;color:w.line;opacity:0.65}
   Rectangle{id:qrPanel;color:"transparent";Layout.alignment:Qt.AlignVCenter;width:300;height:panelColumn.height;visible:login.wideLogin||login.narrowQrOpen
    Column{id:panelColumn;width:300;spacing:10
     Text{anchors.horizontalCenter:parent.horizontalCenter;text:qsTr("Inicia sesión con tu teléfono");color:w.fg;font.pixelSize:17;font.bold:true;horizontalAlignment:Text.AlignHCenter}
     Text{width:parent.width;text:qsTr("Escanea el código desde MusicBox en tu celular para entrar al instante.");color:w.muted;font.pixelSize:12;horizontalAlignment:Text.AlignHCenter;wrapMode:Text.WordWrap;lineHeight:1.3}
     Rectangle{objectName:"linkQrBox";anchors.horizontalCenter:parent.horizontalCenter;width:208;height:208;radius:20;color:musicbox.linkQr.length>0?"#FFFFFF":w.card;border.width:1;border.color:w.line;clip:true;Behavior on color{ColorAnimation{duration:200}}
      Shimmer{anchors.fill:parent;cornerRadius:20;visible:musicbox.linkState==="starting"}
      Image{id:qrImage;objectName:"linkQrImage";readonly property bool ready:status===Image.Ready;anchors.fill:parent;anchors.margins:10;source:musicbox.linkQr;sourceSize.width:200;sourceSize.height:200;fillMode:Image.PreserveAspectFit;smooth:true;mipmap:true;opacity:musicbox.linkQr.length>0?(musicbox.linkState==="expired"||musicbox.linkState==="error"?0.25:1):0;Behavior on opacity{NumberAnimation{duration:200}}}
      Rectangle{anchors.fill:parent;color:Qt.rgba(0.06,0.07,0.09,0.62);visible:musicbox.linkState==="expired"||musicbox.linkState==="error"
       Mb.PillButton{anchors.centerIn:parent;text:qsTr("Actualizar código");variant:"primary";implicitHeight:36;onClicked:musicbox.startLinkLogin()}
      }
     }
     Text{objectName:"linkCode";anchors.horizontalCenter:parent.horizontalCenter;visible:musicbox.linkCode.length>0;text:musicbox.linkCode;color:w.fg;font.pixelSize:19;font.bold:true;font.letterSpacing:5;font.family:"Consolas"}
     Text{objectName:"linkCountdown";anchors.horizontalCenter:parent.horizontalCenter;visible:musicbox.linkState==="waiting"||musicbox.linkState==="expired";font.pixelSize:12;font.bold:true;color:musicbox.linkState==="expired"?"#FF453A":(musicbox.linkRemaining<=20?"#FF9F0A":w.muted);text:musicbox.linkState==="expired"?qsTr("Código expirado"):qsTr("Expira en %1").arg(login.formatQrTimer(musicbox.linkRemaining))}
     Text{objectName:"linkStatus";width:parent.width;horizontalAlignment:Text.AlignHCenter;wrapMode:Text.WordWrap;font.pixelSize:12;lineHeight:1.25;color:musicbox.linkError.length>0?"#FF453A":(musicbox.linkState==="approved"?"#32D74B":w.muted);text:musicbox.linkError.length>0?musicbox.linkError:(musicbox.linkState==="approved"?qsTr("Listo. Entrando…"):musicbox.linkState==="starting"?qsTr("Generando código…"):musicbox.linkState==="waiting"?qsTr("Esperando aprobación en el teléfono…"):"")}
     Mb.PillButton{visible:!login.wideLogin;anchors.horizontalCenter:parent.horizontalCenter;text:qsTr("Cancelar");variant:"secondary";enabled:musicbox.linkState!=="approved";onClicked:{login.narrowQrOpen=false;musicbox.cancelLinkLogin()}}
    }
   }
  }
 }
 NumberAnimation on splashPhase{from:0;to:1;duration:1650;loops:Animation.Infinite;easing.type:Easing.Linear;running:w.splashVisible}
 NumberAnimation on splashIntro{from:0;to:1;duration:650;easing.type:Easing.OutBack;running:true}
 Timer{interval:2100;running:true;repeat:false;onTriggered:w.splashVisible=false}
 Rectangle{id:splash;z:1000;anchors.fill:parent;visible:opacity>0;opacity:w.splashVisible?1:0;color:Mb.Theme.adaptiveColor("#11161C");Behavior on opacity{NumberAnimation{duration:420;easing.type:Easing.InOutCubic}}
  MouseArea{anchors.fill:parent}
  Item{id:splashMark;anchors.centerIn:parent;width:Math.min(250,Math.min(parent.width,parent.height)*.42);height:width;opacity:w.splashIntro;transform:Translate{y:-5*Math.abs(Math.sin(w.splashPhase*Math.PI*2))}
   Image{anchors.fill:parent;source:"../assets/logo_cube.png";fillMode:Image.PreserveAspectFit;smooth:true;mipmap:true;layer.enabled:Mb.Theme.orange;layer.effect:MultiEffect{colorization:1;colorizationColor:"#FF9F43"}}
   Canvas{id:waveCanvas;anchors.fill:parent;onPaint:{var c=getContext("2d");c.reset();var raw=[[18,238],[32,245],[43,238],[56,192],[67,190],[83,282],[94,295],[120,122],[130,128],[148,361],[158,364],[177,244],[187,242],[201,302],[220,312]];var s=Math.min(width/446,height/488);var ox=(width-446*s)/2;var oy=(height-488*s)/2;var pts=[];for(var i=0;i<raw.length;i++){var t=i/(raw.length-1);var travel=Math.sin(w.splashPhase*Math.PI*2-raw[i][0]/446*Math.PI*4);var anchor=Math.sin(t*Math.PI);pts.push([ox+raw[i][0]*s,oy+(raw[i][1]+15*travel*anchor)*s])}c.beginPath();c.moveTo(pts[0][0],pts[0][1]);for(var j=1;j<pts.length-1;j++){var mx=(pts[j][0]+pts[j+1][0])/2;var my=(pts[j][1]+pts[j+1][1])/2;c.quadraticCurveTo(pts[j][0],pts[j][1],mx,my)}c.lineTo(pts[pts.length-1][0],pts[pts.length-1][1]);c.strokeStyle=Mb.Theme.cyan.toString();c.lineWidth=9*s;c.lineCap="round";c.lineJoin="round";c.shadowColor=w.accent.toString();c.shadowBlur=12*s;c.stroke()}Connections{target:w;function onSplashPhaseChanged(){waveCanvas.requestPaint()}}}
  }
 }
}
