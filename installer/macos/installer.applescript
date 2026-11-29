-- "Install videoteca.app": the Mac installer's window. Compiled by
-- .github/workflows/installers.yml with:
--   osacompile -o "Install videoteca.app" installer/macos/installer.applescript
-- The repo files are bundled in Contents/Resources/payload/. Every real step runs in
-- installer/macos/install.sh; this file only shows dialogs and the progress bar.

property stepScript : ""
property payload : ""

on sh(args)
	return do shell script "/bin/bash " & quoted form of stepScript & " " & args
end sh

on t(key)
	return sh("t " & key)
end t

-- Runs a step; on failure shows its last line and quits.
on step(args)
	try
		return sh(args)
	on error errMsg
		set lastLine to last paragraph of errMsg
		display dialog lastLine buttons {t("btnOk")} default button 1 with title t("title") with icon stop
		error number -128
	end try
end step

on yesNo(question, defaultYes)
	if defaultYes then
		set d to t("btnYes")
	else
		set d to t("btnNo")
	end if
	set r to display dialog question buttons {t("btnNo"), t("btnYes")} default button d with title t("title") with icon note
	return (button returned of r) is t("btnYes")
end yesNo

on run
	set payload to (POSIX path of (path to me)) & "Contents/Resources/payload"
	set stepScript to payload & "/installer/macos/install.sh"
	set progress total steps to 8
	set progress completed steps to 0
	set progress description to t("title")

	-- 1. What will happen + Docker's terms
	repeat
		set r to display dialog t("intro") buttons {t("btnCancel"), t("btnTerms"), t("btnContinue")} default button 3 cancel button 1 with title t("title") with icon note
		if button returned of r is t("btnTerms") then
			open location "https://www.docker.com/legal/docker-subscription-service-agreement/"
		else
			exit repeat
		end if
	end repeat

	-- 2. Library folder and options
	set dataRoot to (POSIX path of (path to home folder)) & "Videoteca"
	set r to display dialog t("dataAsk") & return & return & dataRoot buttons {t("btnCancel"), t("btnChange"), t("btnContinue")} default button 3 cancel button 1 with title t("title")
	if button returned of r is t("btnChange") then
		set parentFolder to choose folder with prompt t("dataChoose")
		set dataRoot to (POSIX path of parentFolder) & "Videoteca"
	end if
	set tasks to ""
	if yesNo(t("askAutostart"), true) then set tasks to tasks & "autostart,"
	if yesNo(t("askLan"), true) then set tasks to tasks & "lan,"
	set wantAwake to yesNo(t("askAwake"), false)

	-- 3. Checks
	set progress additional description to t("checking")
	set c to step("check")
	if c contains "lowram" then
		if not yesNo(t("warnRam"), false) then error number -128
	end if
	set progress completed steps to 1

	-- 4. Docker (download, then one password prompt)
	set me_user to short user name of (system info)
	set homeDir to POSIX path of (path to home folder)
	if step("need-docker") is "yes" then
		set progress additional description to t("downloadingDocker")
		step("get-docker")
		display dialog t("adminAsk") buttons {t("btnOk")} default button 1 with title t("title") giving up after 8
		set extra to ""
		if wantAwake then set extra to " awake"
		try
			do shell script "HOME=" & quoted form of homeDir & " /bin/bash " & quoted form of stepScript & " docker-admin " & quoted form of me_user & extra with administrator privileges
		on error errMsg
			display dialog (last paragraph of errMsg) buttons {t("btnOk")} default button 1 with title t("title") with icon stop
			error number -128
		end try
	else if wantAwake then
		try
			do shell script "HOME=" & quoted form of homeDir & " /bin/bash " & quoted form of stepScript & " awake-admin" with administrator privileges
		end try
	end if
	set progress completed steps to 2

	set progress additional description to t("startingDocker")
	step("start-docker")
	set progress completed steps to 3

	-- 5. Files, folders, settings
	set progress additional description to t("preparing")
	step("prepare " & quoted form of payload & " " & quoted form of dataRoot & " " & quoted form of tasks)
	set progress completed steps to 4

	-- 6. Apps
	set progress additional description to t("downloadingApps")
	step("pull")
	set progress completed steps to 5
	set progress additional description to t("starting")
	step("up")
	step("wait-setup")
	step("shortcuts " & quoted form of tasks)
	set progress completed steps to 6

	-- 7. The browser part
	set port to do shell script "grep -E '^SETUP_PORT=' " & quoted form of (homeDir & "Library/Application Support/videoteca/.env") & " | cut -d= -f2"
	open location "http://localhost:" & port & "/"
	set progress additional description to t("openWizard")
	repeat
		if step("configured") is "yes" then exit repeat
		delay 3
	end repeat
	set progress completed steps to 7

	-- 8. Restart media-ops with the Jellyfin key the wizard created
	step("final-up")
	set progress completed steps to 8
	set r to display dialog t("done") buttons {t("btnOk"), t("btnOpen")} default button 2 with title t("title")
	if button returned of r is t("btnOpen") then open location "http://localhost:" & port & "/"
end run
