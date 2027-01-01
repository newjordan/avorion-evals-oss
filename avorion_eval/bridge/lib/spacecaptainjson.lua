-- Minimal JSON encode/decode helper for bridge transport payloads.

local Json = {}

local function isArray(value)
  if type(value) ~= "table" then
    return false, 0
  end

  local maxIndex = 0
  local count = 0
  for key, _ in pairs(value) do
    if type(key) ~= "number" or key < 1 or key % 1 ~= 0 then
      return false, 0
    end
    if key > maxIndex then
      maxIndex = key
    end
    count = count + 1
  end

  if maxIndex ~= count then
    return false, 0
  end

  return true, count
end

local function escapeString(value)
  local escaped = value
    :gsub("\\", "\\\\")
    :gsub("\"", "\\\"")
    :gsub("\b", "\\b")
    :gsub("\f", "\\f")
    :gsub("\n", "\\n")
    :gsub("\r", "\\r")
    :gsub("\t", "\\t")

  escaped = escaped:gsub("[%z\1-\31]", function(char)
    return string.format("\\u%04x", string.byte(char))
  end)

  return "\"" .. escaped .. "\""
end

local function encodeValue(value)
  local valueType = type(value)

  if valueType == "nil" then
    return "null"
  end

  if valueType == "boolean" then
    return value and "true" or "false"
  end

  if valueType == "number" then
    if value ~= value or value == math.huge or value == -math.huge then
      return "null"
    end
    return tostring(value)
  end

  if valueType == "string" then
    return escapeString(value)
  end

  if valueType ~= "table" then
    return "null"
  end

  local asArray, length = isArray(value)
  if asArray then
    local items = {}
    for index = 1, length do
      items[#items + 1] = encodeValue(value[index])
    end
    return "[" .. table.concat(items, ",") .. "]"
  end

  local fields = {}
  for key, fieldValue in pairs(value) do
    if type(key) == "string" then
      fields[#fields + 1] = escapeString(key) .. ":" .. encodeValue(fieldValue)
    end
  end
  return "{" .. table.concat(fields, ",") .. "}"
end

function Json.encode(value)
  return encodeValue(value)
end

local function skipWhitespace(input, index)
  while true do
    local char = input:sub(index, index)
    if char == " " or char == "\n" or char == "\t" or char == "\r" then
      index = index + 1
    else
      return index
    end
  end
end

local function decodeError(message, index)
  return nil, string.format("json decode error at position %d: %s", index, message)
end

local function utf8FromCodepoint(codepoint)
  if codepoint <= 0x7F then
    return string.char(codepoint)
  end

  if codepoint <= 0x7FF then
    local b1 = 0xC0 + math.floor(codepoint / 0x40)
    local b2 = 0x80 + (codepoint % 0x40)
    return string.char(b1, b2)
  end

  if codepoint <= 0xFFFF then
    local b1 = 0xE0 + math.floor(codepoint / 0x1000)
    local b2 = 0x80 + (math.floor(codepoint / 0x40) % 0x40)
    local b3 = 0x80 + (codepoint % 0x40)
    return string.char(b1, b2, b3)
  end

  if codepoint <= 0x10FFFF then
    local b1 = 0xF0 + math.floor(codepoint / 0x40000)
    local b2 = 0x80 + (math.floor(codepoint / 0x1000) % 0x40)
    local b3 = 0x80 + (math.floor(codepoint / 0x40) % 0x40)
    local b4 = 0x80 + (codepoint % 0x40)
    return string.char(b1, b2, b3, b4)
  end

  return ""
end

local parseValue

local function parseString(input, index)
  local start = index
  local output = {}
  index = index + 1

  while index <= #input do
    local char = input:sub(index, index)

    if char == "\"" then
      return table.concat(output), index + 1
    end

    if char == "\\" then
      local nextChar = input:sub(index + 1, index + 1)
      if nextChar == "\"" or nextChar == "\\" or nextChar == "/" then
        output[#output + 1] = nextChar
        index = index + 2
      elseif nextChar == "b" then
        output[#output + 1] = "\b"
        index = index + 2
      elseif nextChar == "f" then
        output[#output + 1] = "\f"
        index = index + 2
      elseif nextChar == "n" then
        output[#output + 1] = "\n"
        index = index + 2
      elseif nextChar == "r" then
        output[#output + 1] = "\r"
        index = index + 2
      elseif nextChar == "t" then
        output[#output + 1] = "\t"
        index = index + 2
      elseif nextChar == "u" then
        local hex = input:sub(index + 2, index + 5)
        local code = tonumber(hex, 16)
        if not code then
          return decodeError("invalid unicode escape", index)
        end
        output[#output + 1] = utf8FromCodepoint(code)
        index = index + 6
      else
        return decodeError("invalid escape sequence", index)
      end
    else
      output[#output + 1] = char
      index = index + 1
    end
  end

  return decodeError("unterminated string", start)
end

local function parseNumber(input, index)
  local start = index
  local chars = input:sub(index)
  local numberToken = chars:match("^%-?%d+%.?%d*[eE]?[+%-]?%d*")

  if not numberToken or numberToken == "" then
    return decodeError("invalid number", index)
  end

  local number = tonumber(numberToken)
  if not number then
    return decodeError("invalid number", index)
  end

  return number, start + #numberToken
end

local function parseArray(input, index)
  local result = {}
  index = index + 1
  index = skipWhitespace(input, index)

  if input:sub(index, index) == "]" then
    return result, index + 1
  end

  local arrayIndex = 1
  while index <= #input do
    local value, nextIndex, err = parseValue(input, index)
    if err then
      return nil, nil, err
    end

    result[arrayIndex] = value
    arrayIndex = arrayIndex + 1
    index = skipWhitespace(input, nextIndex)

    local char = input:sub(index, index)
    if char == "]" then
      return result, index + 1
    end

    if char ~= "," then
      return decodeError("expected ',' or ']'", index)
    end

    index = skipWhitespace(input, index + 1)
  end

  return decodeError("unterminated array", index)
end

local function parseObject(input, index)
  local result = {}
  index = index + 1
  index = skipWhitespace(input, index)

  if input:sub(index, index) == "}" then
    return result, index + 1
  end

  while index <= #input do
    if input:sub(index, index) ~= "\"" then
      return decodeError("expected string key", index)
    end

    local key, afterKey, keyErr = parseString(input, index)
    if keyErr then
      return nil, nil, keyErr
    end

    index = skipWhitespace(input, afterKey)
    if input:sub(index, index) ~= ":" then
      return decodeError("expected ':'", index)
    end

    index = skipWhitespace(input, index + 1)
    local value, afterValue, valueErr = parseValue(input, index)
    if valueErr then
      return nil, nil, valueErr
    end

    result[key] = value
    index = skipWhitespace(input, afterValue)

    local char = input:sub(index, index)
    if char == "}" then
      return result, index + 1
    end

    if char ~= "," then
      return decodeError("expected ',' or '}'", index)
    end

    index = skipWhitespace(input, index + 1)
  end

  return decodeError("unterminated object", index)
end

function parseValue(input, index)
  index = skipWhitespace(input, index)
  local char = input:sub(index, index)

  if char == "{" then
    return parseObject(input, index)
  end

  if char == "[" then
    return parseArray(input, index)
  end

  if char == "\"" then
    local value, nextIndexOrErr, err = parseString(input, index)
    if err then
      return nil, nil, err
    end
    return value, nextIndexOrErr
  end

  if char == "-" or char:match("%d") then
    local value, nextIndexOrErr, err = parseNumber(input, index)
    if err then
      return nil, nil, err
    end
    return value, nextIndexOrErr
  end

  if input:sub(index, index + 3) == "true" then
    return true, index + 4
  end

  if input:sub(index, index + 4) == "false" then
    return false, index + 5
  end

  if input:sub(index, index + 3) == "null" then
    return nil, index + 4
  end

  return decodeError("unexpected token", index)
end

function Json.decode(input)
  if type(input) ~= "string" then
    return nil, "json decode error: input must be a string"
  end

  local value, indexOrErr, err = parseValue(input, 1)
  if err then
    return nil, err
  end

  local nextIndex = skipWhitespace(input, indexOrErr)
  if nextIndex <= #input then
    return nil, string.format("json decode error: trailing content at %d", nextIndex)
  end

  return value, nil
end

return Json
