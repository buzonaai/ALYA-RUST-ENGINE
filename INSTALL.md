# Installing Alya (beginner guide, Windows 10 or 11, 64-bit)

You need about 20 minutes and an internet connection. You will not need to type any programming commands.

## Step 1 - Install Python 3.12 (64-bit)

Alya needs **Python 3.12, 64-bit**. Other versions, including the newest one (3.14), do not work with
Alya's audio packages yet.

1. Open https://www.python.org/downloads/windows/ in your browser.
2. Find the newest **3.12.x** release and download **"Windows installer (64-bit)"**.
3. Run the installer.
4. On the first screen, tick **"Add python.exe to PATH"** at the bottom, and keep **"py launcher"** ticked.
5. Click **Install Now** and wait for it to finish.

If you already have Python 3.14 installed, you can keep it. Alya uses its own copy of Python 3.12.

## Step 2 - Get your Groq key (free)

1. Go to https://console.groq.com/keys and sign in.
2. Create a key and copy it. You will paste it in Step 4.

## Step 3 - Run the setup

1. Unzip the Alya folder somewhere easy to find, such as your Desktop.
2. Open the folder and **double-click `setup.bat`**.
3. A black window appears. It goes through six steps and shows which one it is on.
   Wait for "Setup finished". This takes several minutes the first time.

If the window says **"Python 3.12 (64-bit) was not found"**, follow the instructions it shows, then run
`setup.bat` again.

## Step 4 - Paste your Groq key

When the setup asks **"Paste your Groq API key"**, paste the key and press Enter. The key is saved for your
Windows account only. You will not see it on screen. Press Enter alone to skip it and add it later.

## Step 5 - Start Alya

Double-click **`run_alya.bat`**. Alya's small orb appears on your screen. Double-click the orb to open the chat window.

Keep the black console window open while Alya runs. It shows problems in plain words.

## If something goes wrong

- **The setup says "SETUP STOPPED".** Read the line above that starts with `ERROR`, and the list at the bottom
  of the window. It names the package that failed. Then run `setup.bat` again.
- **"Microsoft Visual C++ 14.0 or greater is required".** You are using Python 3.14 or another version. Install
  Python 3.12 (Step 1) and run `setup.bat` again. It will rebuild Alya's environment for you.
- **Alya says a feature is off** (for example Spotify or YouTube). That feature's optional package did not install.
  Run `setup.bat` again. Alya still works without it.
- **Anything else.** See TROUBLESHOOTING.md. Your log file is at `%APPDATA%\Alya\alya.log`.

## Updating later

Run `setup.bat` again. It checks everything and installs only what is missing.
