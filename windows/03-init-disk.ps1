# Initializes and formats a disk for videoteca's data (books, audiobooks, movies, shows,
# backups -- everything HOST_DATA_ROOT points to in .env).
#
# IMPORTANT - first run ONLY this line to identify the right disk:
#   Get-Disk | Format-Table Number, FriendlyName, Size, PartitionStyle
# The new disk shows up as RAW / with no partitions. DO NOT run the rest of this script until
# you've confirmed the right number in $DiskNumber -- it erases the disk.

$DiskNumber = $null   # <-- set after running Get-Disk, e.g. $DiskNumber = 1
$DriveLetter = "D"
$VolumeLabel = "VideotecaData"
$DataFolder = "videoteca-data"

if ($null -eq $DiskNumber) {
    Write-Host "Run 'Get-Disk' first and set `$DiskNumber` above. Aborting."
    exit 1
}

Initialize-Disk -Number $DiskNumber -PartitionStyle GPT -PassThru |
    New-Partition -DriveLetter $DriveLetter -UseMaximumSize |
    Format-Volume -FileSystem NTFS -NewFileSystemLabel $VolumeLabel -Confirm:$false

Write-Host "Disk $DiskNumber formatted as NTFS, drive $DriveLetter`:, label $VolumeLabel"

$root = "$DriveLetter`:\$DataFolder"
New-Item -ItemType Directory -Force -Path "$root\media\movies" | Out-Null
New-Item -ItemType Directory -Force -Path "$root\media\series" | Out-Null
New-Item -ItemType Directory -Force -Path "$root\media\books\ebooks" | Out-Null
New-Item -ItemType Directory -Force -Path "$root\media\books\audiobooks" | Out-Null
New-Item -ItemType Directory -Force -Path "$root\backups\config" | Out-Null

Write-Host "Folder layout created in $root"
Write-Host "Next: share this drive with Docker Desktop (Settings > Resources > File Sharing)"
Write-Host "and set HOST_DATA_ROOT in .env as seen from WSL2, e.g. /mnt/$($DriveLetter.ToLower())/$DataFolder"
