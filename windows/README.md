[English](README.md) · [Español](README.es.md)

[Windows x64 · Beta 4](https://github.com/cenarius1985/UTE-Bone-MRI/releases/download/windows-v0.1.0-beta.4/MRI-US-Docker.exe) · [SHA-256](https://github.com/cenarius1985/UTE-Bone-MRI/releases/download/windows-v0.1.0-beta.4/MRI-US-Docker.exe.sha256)

# Windows x64 · Docker Engine on WSL2

> **Research only. Do not use for diagnosis.** This unsigned prerelease has passed packaging and simulated startup checks. End-to-end installation on a clean Windows host remains unverified.

## Install

1. Use Windows 11 x64 with virtualization and current WSL2. Run `wsl --version`. If necessary, run `wsl --install --no-distribution` as an administrator and restart when prompted.
2. Download the [executable and checksum](https://github.com/cenarius1985/UTE-Bone-MRI/releases/tag/windows-v0.1.0-beta.4). Compare `Get-FileHash .\MRI-US-Docker.exe -Algorithm SHA256` with the published value.
3. Choose English or Spanish and an empty NTFS directory under your own account, outside shared or synchronized folders. Keep port 5770 available. The installation needs Internet access and disk space for Ubuntu, container images, Julia caches and your research data.
4. The launcher verifies the Ubuntu image, imports a private WSL2 distribution named MRI-US, installs Docker Engine and Compose, builds the services and opens [the dashboard](http://localhost:5770/). Docker Desktop and Kiri are not required. Install a WSL-compatible NVIDIA driver on Windows if you want GPU support.
5. Keep the console open. The initial user and password are stored as DEFAULT_ADMIN_USER and DEFAULT_ADMIN_PASS in the installation's private .env.local file. Change the password after signing in.

## Start, stop and update

Open the installed copy of MRI-US-Docker.exe to start. Use `.\MRI-US-Docker.exe --stop` from the installation folder to stop services without deleting volumes. Use a new download from outside the installation directory to update an existing installation. Back up the database, .env.local and resultados first. Do not delete SistemaWSL or unregister the distribution to troubleshoot. Only one active installation is supported per Windows user.

To check GPU visibility, run `wsl -d MRI-US -u root -- /usr/lib/wsl/lib/nvidia-smi -L`. Review network access and firewall rules before sharing any services.

## Connect an optional model

Start Ollama or LM Studio yourself. Open [AI settings](http://localhost:5770/admin/settings/llm), select a preset, save, test, and choose a model. Ollama defaults to `http://host.docker.internal:11434/v1` and LM Studio to `http://host.docker.internal:1234/v1`. Each user has one custom connection. Under WSL NAT the alias uses the Windows gateway. Change the URL if your network differs. A loopback-only server may be unreachable from Linux. Restrict access to the required source.

## Developer checks

Build with `python windows/build.py` on Windows with Python, Git and the .NET Framework compiler. Run `python windows/test_package.py` to extract into a temporary directory and validate Compose. Run `python windows/test_server.py IMAGE` with a local Linux image containing Bash to simulate startup. The verification mode does not install a distribution.

## Storage and removal

Choose two separate locations such as `C:\Apps\UTE` and `D:\Research\UTE`. The second folder owns **resultados**, the credentials and the WSL2 disk under **.mri-us**. Put raw files under `resultados/reconstruccion_radial/data/<study>`. Container paths stay stable. The launcher translates the selected path on each startup.

1. Finish all jobs. From the installed application directory run `.\MRI-US-Docker.exe --prepare-uninstall`. It stops the application and exports a timestamped MongoDB archive to the data folder. Stop if the command fails. Verify the archive and keep an independent backup.
2. Terminate the active distribution after shutdown using `wsl --terminate NAME`. Remove only the application folder. Keep the entire data folder and its private configuration. Never run `wsl --unregister MRI-US` or `docker compose down -v` as part of ordinary removal.
3. To reinstall, choose a new application folder and the same data folder on the same machine and Windows account. Do not move a registered WSL disk. A missing drive must be reconnected. Restoration on a new machine requires a separate migration of the WSL distribution or a MongoDB restore.

For manual Compose installations, set MRI_RESULTS_ROOT to an absolute path to the resultados folder and MRI_HOST_RESULTS_ROOT to its user-facing equivalent. Manual installations retain MongoDB in a separate Docker volume. Back it up independently.

### Move existing projects

In **Administration → Project storage**, select **Change folder**. The picker opens on the Windows host. Alternatively run `.\MRI-US-Docker.exe --settings en` from the installation directory. Finish all jobs, close files, make an independent backup and select an empty local NTFS folder outside both the installation and the source.

The launcher stops writes, archives MongoDB, stops the active WSL distribution and copies the results, configuration and virtual disk. Reserve enough free space for a complete copy, including the expanded disk file. It checks SHA-256 hashes, registers the copy separately and checks Compose, mounts, database and HTTP access before committing the folder selection. Keep both drives connected until this process completes. The old data and stopped distribution remain available. Do not start both copies simultaneously.

If a copy fails, the previous selection remains active. Restart the launcher and check the original data. Never activate a destination marked `.migration-incomplete`. After a move, the active distribution name is in `.mri-us/distribution` in the selected data folder. Substitute that name for MRI-US in WSL commands. Never move the virtual disk manually. Migration of a real WSL2 installation still requires validation on a clean test machine.

## Browser language

On the first launch, the installer opens the dashboard with the selected language. A saved browser preference takes precedence. Use EN / ES on the sign-in page or in the header to change it at any time. Both catalogs are in the executable. No translation server or model download is required.
