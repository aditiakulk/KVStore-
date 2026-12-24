#pragma once

#include <string>
#include <sstream>
#include <vector>

// dead simple line protocol, not RESP:
//   SET <key> <value>\n   -> +OK\n
//   GET <key>\n           -> +<value>\n   or   -NOTFOUND\n
//   DEL <key>\n           -> +OK\n         or   -NOTFOUND\n
//   ADD <key> <value>\n   -> +OK\n         (only sets it if it's missing)
//   DUMP\n                -> <key> <value>\n for everything, then +OK\n

struct Command {
    enum class Type { GET, SET, ADD, DEL, DUMP, UNKNOWN } type = Type::UNKNOWN;
    std::string key;
    std::string value;
};

inline Command parse_command(const std::string& line) {
    std::istringstream iss(line);
    std::string op;
    iss >> op;

    Command cmd;
    if (op == "GET") {
        cmd.type = Command::Type::GET;
        iss >> cmd.key;
    } else if (op == "SET" || op == "ADD") {
        cmd.type = op == "SET" ? Command::Type::SET : Command::Type::ADD;
        iss >> cmd.key;
        std::getline(iss, cmd.value);
        if (!cmd.value.empty() && cmd.value[0] == ' ') cmd.value.erase(0, 1);
    } else if (op == "DEL") {
        cmd.type = Command::Type::DEL;
        iss >> cmd.key;
    } else if (op == "DUMP") {
        cmd.type = Command::Type::DUMP;
    }
    return cmd;
}
