// Importing a game into LocalState\games through the phone's folder picker
// (importer.cpp).

#pragma once

#include <string>

struct ImportStatus {
    // idle, picking, cancelled, listing, copying, done, failed
    std::string state = "idle";
    std::string name;  // the picked folder's name
    std::string path;  // where it is copied to
    std::string error;
    int total = 0;     // files found so far
    int done = 0;      // files copied
};

// Lines of the import's progress go here (the shell's log).
void ImportSetLog(void (*log)(const char *));

// Shows the folder picker and, if a game is picked, copies it. Call on the
// view's thread. False if an import is already running.
bool ImportStart();

ImportStatus ImportGetStatus();
