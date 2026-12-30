
# Project title
SplitSermon

# Project description
- church audio recorder and editor
- Meant to record an entire church service and then split it into separate tracks for the sermonette, announcements, sermon, etc.

# Icon
- The icon should be a stylized S made from a thick rectangular dark timeline edit box with a waveform drawn on it twisted into the shape of an S, with an edit cut line cutting the middle of the S in a cut from upper right to bottom left.
- The image should display about 2 inches tall on a screen, whatever makes sense for an application startup splash screen.
- The image should follow modern UI styling, such as Apple Glass, or Windows Aero.
- A set of smaller icons should also be made matching the large icon which can be used for system tray icons, launcher icons, etc.
- I have a draft of an icon in the local icon/ directory

# Features
- Recording and playback of the full service
- Visual audio timeline for editing audio.
- Complete service should be saved with a logical consistent folder structure, probably with a prefix and a date/time.
- Metadata should be applied to the tracks.

# UI layout
- At the top will be the recording control buttons with the visual timeline underneath. Once the sermon is recorded and the recording is stopped and saved, the top recording elements will hide, the timeline will slide from the botton of the window to the top of the window, and the editing buttons will display at the bottom.
- All buttons for recording should be visible during recording, and all buttons and fields for editing should be visible when editing.
- At the end of the editing session, the separate tracks should be exported.
- The recording controls will have a record/stop button, and a pause/resume button.
- There will also be a schedule start time button. When it is clicked a field will appear where a future time can be specified. When the time is reached the recording will automatically be started. A maximum recording length, or an automatic stop time can also be specified.
- The location that the recordings are stored should be displayed, as well as the directory where edited files are saved. It might make sense to have a permenant section on the right side with file paths. The paths should be stored in the config when updated.
- There should be a button with an option to load an existing mp3 file for editing.
- Tooltip help should be available when necessary. For instance, the configuration path should have a tooltip which says that the configuration is stored at that path, and that it can be copied to another system.

# Configuration
- A config.json file should be stored which is actively updated with settings as they are changed.
- Template configurations should be applied for metadata. Defaults should be applied at first, and updated settings should be saved for things like track titles. There should be a way to revert each field, like an "undo" icon/button next to each field to reset it. If the fields are important, then some sort of confirmation may be requsted if it makes sense.
- Configuration should be stored in a logical place inside a project directory. A path/link to the configuration should be visible in the user interface. Moving to a separate project directory should make a separate configuration for that project. The application should automatically re-open the most recent project/configurations. This way someone could use the application to record normal church services with one configuration, and then use it for an event with another configuration, without messing up the first configuration. It should be file/folder based, and not use a database.

# System requirements
- A language should be chosen which makes implementation for Linux, macOS and Windows as easy as possible.
- The application should be cross-platform.
- The application should be packaged nicely, like Appimage/.deb/.rpm on Linux, a .dmg with an .app inside of it on macOS, an .exe installer on Windows, etc.

# Publishing
- The application will be stored in Github, and published through Github releases.

# Audio settings
- raw recordings should happen in high quality wav format. Recordings should be saved to a temp directory where they can be recovered from in event of failure. If there are recordings in the temp directory, the user should be prompted with a dialog box. Recording names should have a logical name like recording_<datetime>.wav so users can easily figure out which recording they want to recover.
- once the recording has finished, the sermon should be exported in its entirety as an mp3 file
- sermons should be encoded by default in a default 192 kbps variable bitrate mono when exporting both as a complete services file, and when exporting tracks.

# Audio editing
- cuts can be placed in the timeline to split tracks. Ideally there should be a start and end cut button to define the bounds of a track, and a delete subsection if a chunk needs to be removed from a track. For instance, a sermonette track could have a good start, then there could be an audio issue so there is 30 seconds of bad audio, then the rest of the message. I would want to define the start and end of the sermonette, but remove the glitch.
- Multiple tracks can be cut from a single recording. From a full length recording, there will usually be 3 or more sequential tracks. The tracks often have dead space between them when speakers are walking off stage, and others are walking on stage. This dead space should be removable.
- Selecting a track should populate the metadata editor fields for the track in the metadata ui area. Changes made to the metadata are saved for the track when another track is selected, and will be applied during export. Default metadata should be populated.
- Keyboard controls should be available for editing. Space should play/pause, c should cut, left-right arrows should move the cursor in the timeline. Additionally, j, k, h, and l should move the cursor. j, k should be left and right, and h, l should jump left and right by an entire visual frame.
- zoom should be available for precisely placing the cursor

# Automatic editing (stretch goal)
- automatic editing of services
- tracks will be delimited based on who is speaking, order, and track length
- the service order usually follows one of these patterns, and this information can be used to make an educated guess.
  - 3 songs, prayer, sermonette, announcements, sermon, song, prayer
  - 3 songs, prayer, sermonette, song, announcements, sermon, song, prayer
  - 3 songs, prayer, sermonette, song, announcements, song, sermon, song, prayer
  - 3 songs, prayer, sermonette, announcements, sermon, song, prayer, local announcements
  - 3 songs, prayer, sermonette, announcements, song, sermon, song, prayer, local announcements
- sermonettes are usually 10-20 minutes, and sermons are usually 45-90 minutes
- the speaker/song leader will change for every transition
- the song leader is the MC, and will announce the prayer, the sermonette, announcements, sermon, etc. before each one.
- we only want to save the sermonette, announcements, and sermon. The songs and other MC interactions can be discarded.
- the auto-editing should be applied by clicking an auto-edit button. Edits should be made to the timeline as though a user were editing the timeline. After the edits are applied, a user should then be able to continue editing if desired, before exporting files as normal.
- Optional recognition and voice stamps should be saved in a database, so speakers can be automatically set as the Artist in the track metadata. When a speaker is recognized based on 3 points throughout the message, the metadata for that track is updated to the speaker.

# Design standards
- Defaults metadata values for things like placeholders should use only lower case and underscore characters.
- The main window should contain all information. There should be no alternate menus with additional information. Simplicity and usability should be preferred over additional features.
- File paths should be standardized around a root directory.

# Project Structure
- design documentation should be saved in a docs folder
- a mono-repo should be used, with folders for the source code, and folders for each of the platforms (windows, macos, linux, etc.)

# License
- GPL


