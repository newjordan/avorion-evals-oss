-- /omnispacecontrol <player-index> <operation> <arg1> <arg2> <arg3> <arg4> <request-id>
-- Responses are tagged JSON lines in the server log. Avorion sandboxes file
-- I/O for mod command scripts, so the runner joins by the unique request ID.

local function escape(value)
    return "\"" .. tostring(value or "")
        :gsub("\\", "\\\\")
        :gsub("\"", "\\\"")
        :gsub("\n", "\\n")
        :gsub("\r", "\\r")
        :gsub("\t", "\\t") .. "\""
end

local function isArray(value)
    if type(value) ~= "table" then return false, 0 end
    local count, maximum = 0, 0
    for key, _ in pairs(value) do
        if type(key) ~= "number" or key < 1 or key % 1 ~= 0 then return false, 0 end
        count = count + 1
        maximum = math.max(maximum, key)
    end
    return count == maximum, count
end

local function encode(value)
    local kind = type(value)
    if kind == "nil" then return "null" end
    if kind == "boolean" then return value and "true" or "false" end
    if kind == "number" then return tostring(value) end
    if kind == "string" then return escape(value) end
    if kind ~= "table" then return "null" end
    local array, length = isArray(value)
    local parts = {}
    if array then
        for index = 1, length do parts[#parts + 1] = encode(value[index]) end
        return "[" .. table.concat(parts, ",") .. "]"
    end
    for key, item in pairs(value) do
        if type(key) == "string" then
            parts[#parts + 1] = escape(key) .. ":" .. encode(item)
        end
    end
    table.sort(parts)
    return "{" .. table.concat(parts, ",") .. "}"
end

local function emitResult(requestId, result)
    print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId) .. " " .. encode(result))
end

local DRIVER = [==[
package.path = package.path
    .. ";data/scripts/lib/?.lua"
    .. ";data/scripts/?.lua"

local function jsonEscape(value)
    return "\"" .. tostring(value or "")
        :gsub("\\", "\\\\"):gsub("\"", "\\\"")
        :gsub("\n", "\\n"):gsub("\r", "\\r"):gsub("\t", "\\t") .. "\""
end

local function jsonEncode(value)
    local kind = type(value)
    if kind == "nil" then return "null" end
    if kind == "boolean" then return value and "true" or "false" end
    if kind == "number" then return tostring(value) end
    if kind == "string" then return jsonEscape(value) end
    if kind ~= "table" then return "null" end
    local array, count, maximum = true, 0, 0
    for key, _ in pairs(value) do
        if type(key) ~= "number" or key < 1 or key % 1 ~= 0 then array = false; break end
        count = count + 1
        maximum = math.max(maximum, key)
    end
    if array and count == maximum then
        local parts = {}
        for index = 1, maximum do parts[#parts + 1] = jsonEncode(value[index]) end
        return "[" .. table.concat(parts, ",") .. "]"
    end
    local parts = {}
    for key, item in pairs(value) do
        if type(key) == "string" then
            parts[#parts + 1] = jsonEscape(key) .. ":" .. jsonEncode(item)
        end
    end
    table.sort(parts)
    return "{" .. table.concat(parts, ",") .. "}"
end

local function vector(value)
    if not value then return {0, 0, 0} end
    return {value.x or 0, value.y or 0, value.z or 0}
end

local function bootstrapCraft(player)
    local existing
    for _, entity in pairs({Sector():getEntities()}) do
        if entity.factionIndex == player.index
            and entity:getValue("omnispace.bootstrap_fixture_version") == 2 then
            existing = entity
            break
        end
    end
    -- Only a marked evaluation craft may be reset. Leave other entities intact.
    if existing
        and existing:getValue("omnispace.bootstrap_fixture_version") == 2 then
            local resetPosition = Matrix()
            resetPosition.translation = vec3(25000, 0, 0)
            existing.position = resetPosition
            pcall(function()
                Velocity(existing.index).velocity = dvec3(0, 0, 0)
            end)
            local control = ControlUnit(existing.index)
            if control then
                pcall(function() control.autoPilotEnabled = false end)
                pcall(function() control:stopShip() end)
                pcall(function() control:stopSteering() end)
            end
            existing.crew = existing.idealCrew
            existing.durability = existing.maxDurability
            existing.shieldDurability = existing.shieldMaxDurability
            existing:setValue("omnispace.scored_craft", true)
            existing:setValue("omnispace.scenario_entity", true)
            existing:setValue("omnispace.npc_autopilot_disabled", true)
            player:setValue("omnispace.bootstrap_craft_id", tostring(existing.id))
            return existing, nil, false
    end

    local ShipUtility = include("shiputility")
    local ShipGenerator = include("shipgenerator")
    local ship = existing
    local created = false
    if not ship then
        local position = Matrix()
        position.translation = vec3(25000, 0, 0)
        ship = ShipGenerator.createShip(player, position, 500)
        if not ship then
            return nil, "ShipGenerator.createShip returned nil", false
        end
        ship.name = "Omnispace Evaluation Craft v2"
        created = true
    end

    ShipUtility.addArmedTurretsToCraft(ship, 2)
    local SectorTurretGenerator = include("sectorturretgenerator")
    local generator = SectorTurretGenerator()
    local x, y = Sector():getCoordinates()
    local mining = generator:generate(
        x, y, 0, Rarity(RarityType.Common),
        WeaponType.RawMiningLaser, Material(MaterialType.Iron))
    if mining then ShipUtility.addTurretsToCraft(ship, mining, 2) end
    ship.crew = ship.idealCrew
    ship.durability = ship.maxDurability
    ship.shieldDurability = ship.shieldMaxDurability
    ship:setValue("uncovered_mineable_material", 2)
    ship:setValue("omnispace.scored_craft", true)
    ship:setValue("omnispace.scenario_entity", true)
    ship:setValue("omnispace.npc_autopilot_disabled", true)
    ship:setValue("omnispace.bootstrap_fixture", true)
    ship:setValue("omnispace.bootstrap_fixture_version", 2)
    player:setValue("omnispace.bootstrap_craft_id", tostring(ship.id))
    player:setShipAvailability(ship.name, ShipAvailability.Available)
    local senderInfo = makeCallbackSenderInfo(ship)
    player:sendCallback("onShipCreationFinished", senderInfo, ship.id, false)
    return ship, nil, created
end

local function playerProof(player, knownCraft)
    local prefix = "omnispace.client_proof."
    local craft = knownCraft or player.craft
    local proof = {
        episode_id = tostring(player:getValue(prefix .. "episode_id") or ""),
        player_id = tostring(player:getValue(prefix .. "player_id") or ""),
        controlled_entity_id = tostring(player:getValue(prefix .. "controlled_entity_id") or ""),
        camera_entity_id = tostring(player:getValue(prefix .. "camera_entity_id") or ""),
        sector = {
            tonumber(player:getValue(prefix .. "sector_x")) or 0,
            tonumber(player:getValue(prefix .. "sector_y")) or 0,
        },
        client_runtime = tonumber(player:getValue(prefix .. "client_runtime")) or 0,
        observation_id = tostring(player:getValue(prefix .. "observation_id") or ""),
        nonce = tostring(player:getValue(prefix .. "nonce") or ""),
        -- Derived by the client from live steering state; requested_ui_state is
        -- what the server ASKED it to say and is diagnostic only.
        ui_state = tostring(player:getValue(prefix .. "ui_state") or ""),
        requested_ui_state = tostring(
            player:getValue(prefix .. "requested_ui_state") or ""),
        sequence = tonumber(player:getValue(prefix .. "sequence")) or 0,
        steering_enabled = player:getValue(prefix .. "steering_enabled") == true,
        mouse_steering_enabled = player:getValue(prefix .. "mouse_steering_enabled") == true,
        show_mouse = player:getValue(prefix .. "show_mouse") == true,
        mouse_x = tonumber(player:getValue(prefix .. "mouse_x")) or 0,
        mouse_y = tonumber(player:getValue(prefix .. "mouse_y")) or 0,
        -- Frames the client's HUD callback actually drew. Equal across two
        -- consecutive heartbeats == the client is rendering nothing (loading
        -- screen), which is the one state where every other field still tells
        -- the truth while the picture is black.
        hud_render_count = tonumber(player:getValue(prefix .. "hud_render_count")) or 0,
    }
    local previous = {
        episode_id = tostring(player:getValue(prefix .. "previous_episode_id") or ""),
        player_id = tostring(player:getValue(prefix .. "previous_player_id") or ""),
        controlled_entity_id = tostring(player:getValue(prefix .. "previous_craft_id") or ""),
        camera_entity_id = tostring(player:getValue(prefix .. "previous_camera_entity_id") or ""),
        sector = {
            tonumber(player:getValue(prefix .. "previous_sector_x")) or 0,
            tonumber(player:getValue(prefix .. "previous_sector_y")) or 0,
        },
        client_runtime = tonumber(player:getValue(prefix .. "previous_client_runtime")) or 0,
        observation_id = tostring(player:getValue(prefix .. "previous_observation_id") or ""),
        nonce = tostring(player:getValue(prefix .. "previous_nonce") or ""),
        ui_state = tostring(player:getValue(prefix .. "previous_ui_state") or ""),
        sequence = tonumber(player:getValue(prefix .. "previous_sequence")) or 0,
        steering_enabled = player:getValue(prefix .. "previous_steering_enabled") == true,
        mouse_steering_enabled = player:getValue(prefix .. "previous_mouse_steering_enabled") == true,
        show_mouse = player:getValue(prefix .. "previous_show_mouse") == true,
        mouse_x = tonumber(player:getValue(prefix .. "previous_mouse_x")) or 0,
        mouse_y = tonumber(player:getValue(prefix .. "previous_mouse_y")) or 0,
        hud_render_count = tonumber(
            player:getValue(prefix .. "previous_hud_render_count")) or 0,
    }
    local state = {player_id = tostring(player.index), craft_id = ""}
    if craft then
        state.craft_id = tostring(craft.id)
        state.position = vector(craft.translationf)
        state.hull = craft.durability
        state.max_hull = craft.maxDurability
        state.shield = craft.shieldDurability
        -- Velocity lives on the VELOCITY component, not Physics. This block
        -- used to construct Physics(craft.index) and then stamp a literal
        -- {0,0,0}, so every proof reported a motionless craft and any
        -- "did the commanded hull actually move?" check was answered by a
        -- constant. game-scripts/commands/world.lua learned the same lesson.
        state.velocity = {0, 0, 0}
        pcall(function()
            state.velocity = vector(Velocity(craft.index).velocity)
        end)
    end
    return proof, previous, state
end

function run(playerIndex, operation, arg1, arg2, arg3, arg4, requestId)
    local player = Player(tonumber(playerIndex))
    local out = {ok = false, operation = operation, spawned = false}
    if not player then
        out.error = "player not found"
        print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId) .. " " .. jsonEncode(out))
        return
    end
    local craft
    if operation ~= "bootstrap" then craft = player.craft end
    if operation == "bootstrap" then
        local errorMessage, created
        craft, errorMessage, created = bootstrapCraft(player)
        if not craft then
            out.error = "craft bootstrap failed: " .. tostring(errorMessage)
            print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId) .. " " .. jsonEncode(out))
            return
        end
        out.spawned = created == true
    end
    if not craft then
        out.error = "player has no craft"
        print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId) .. " " .. jsonEncode(out))
        return
    end

    if operation == "begin" then
        Sector():addScriptOnce("omnispaceepisodecontroller.lua")
        Sector():invokeFunction(
            "omnispaceepisodecontroller.lua", "beginEpisode", arg1, arg2)
        craft:addScriptOnce("omnispaceeventrecorder.lua", arg1)
        craft:invokeFunction(
            "omnispaceeventrecorder.lua", "beginEpisode", arg1)
    elseif operation == "freeze" then
        Sector():invokeFunction(
            "omnispaceepisodecontroller.lua", "setDecisionFrozen",
            tostring(arg1) == "1")
    elseif operation == "window" then
        Sector():invokeFunction(
            "omnispaceepisodecontroller.lua", "beginWindow",
            arg1, tonumber(arg2) or 0)
    elseif operation == "finish" then
        Sector():invokeFunction(
            "omnispaceepisodecontroller.lua", "finishEpisode", arg1)
    elseif operation ~= "bootstrap" and operation ~= "proof"
        and operation ~= "receipts" and operation ~= "events" then
        out.error = "unknown operation"
        print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId) .. " " .. jsonEncode(out))
        return
    end

    local current, previous, state = playerProof(player, craft)
    local x, y = Sector():getCoordinates()
    out.ok = true
    out.current_heartbeat = current
    out.previous_heartbeat = previous
    out.state = state
    out.server = {
        episode_id = tostring(Sector():getValue("omnispace.episode_id") or ""),
        player_id = tostring(player.index),
        controlled_entity_id = tostring(craft.id),
        sector = {x, y},
        server_runtime = Server().runtime,
        engine_runtime = tonumber(Sector():getValue("omnispace.engine_runtime")) or 0,
        phase = tostring(Sector():getValue("omnispace.phase") or ""),
        decision_frozen = Sector():getValue("omnispace.decision_frozen") == true,
        window_kind = tostring(Sector():getValue("omnispace.window_kind") or ""),
        window_target = tonumber(Sector():getValue("omnispace.window_target")) or 0,
        window_elapsed = tonumber(Sector():getValue("omnispace.window_elapsed")) or 0,
    }
    if operation == "receipts" then
        local after = tonumber(arg1) or 0
        local latest = tonumber(player:getValue("omnispace.input_receipt.latest_sequence")) or 0
        out.receipts = {}
        for sequence = after + 1, latest do
            local slot = sequence % 64
            local prefix = "omnispace.input_receipt." .. tostring(slot) .. "."
            if tonumber(player:getValue(prefix .. "sequence")) == sequence then
                out.receipts[#out.receipts + 1] = {
                    sequence = sequence,
                    kind = tostring(player:getValue(prefix .. "kind") or ""),
                    name = tostring(player:getValue(prefix .. "name") or ""),
                    down = player:getValue(prefix .. "down") == true,
                    control_action = tostring(player:getValue(prefix .. "control_action") or ""),
                    client_runtime = tonumber(player:getValue(prefix .. "client_runtime")) or 0,
                }
            end
        end
        out.latest_sequence = latest
    elseif operation == "events" then
        local code, recorded = craft:invokeFunction(
            "omnispaceeventrecorder.lua", "drain", tonumber(arg1) or 0)
        out.events = type(recorded) == "table" and recorded or {}
    end
    print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId) .. " " .. jsonEncode(out))
    return craft.id
end
]==]

local FACTION_DRIVER = [==[
function activate(craftId, requestId)
    local player = Player()
    if not player then
        print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId)
            .. " {\"error\":\"player unavailable\",\"ok\":false}")
        return
    end
    local id = Uuid(tostring(craftId))
    local craft = Entity(id)
    if craft then
        player.craft = craft
    else
        player.craftIndex = id
    end
    player:addScriptOnce("omnispacecraftcontroller.lua")
    player:addScriptOnce("omnispaceclientproof.lua")
    print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId)
        .. " {\"controlled_entity_id\":\"" .. tostring(player.craftIndex)
        .. "\",\"ok\":true,\"operation\":\"activate\"}")
end

function beginEpisode(episodeId, craftId, requestId)
    local player = Player()
    local craft = Entity(Uuid(tostring(craftId)))
    if not player or not craft or craft.factionIndex ~= player.index then
        print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId)
            .. " {\"error\":\"episode craft unavailable\",\"ok\":false}")
        return
    end
    player.craft = craft
    player:setValue("omnispace.episode_id", tostring(episodeId or ""))
    player:setValue("omnispace.expected_craft_id", tostring(craft.id))
    craft:setValue("omnispace.episode_id", tostring(episodeId or ""))
    craft:setValue("omnispace.player_index", player.index)
    craft:setValue("omnispace.scored_craft", true)
    craft:setValue("omnispace.scenario_entity", true)
    craft:setValue("omnispace.npc_autopilot_disabled", true)
    player:addScriptOnce("omnispacecraftcontroller.lua")
    player:addScriptOnce("omnispaceclientproof.lua")
    player:addScriptOnce("omnispaceinputreceipt.lua")
    player:invokeFunction(
        "omnispacecraftcontroller.lua", "assignEpisodeCraft",
        episodeId, tostring(craft.id), player.index)
    player:invokeFunction(
        "omnispaceinputreceipt.lua", "beginCapture", episodeId)
    print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId)
        .. " {\"controlled_entity_id\":\"" .. tostring(craft.id)
        .. "\",\"ok\":true,\"operation\":\"begin-player\"}")
end

function prepareObservation(observationId, nonce, uiState, fiducial, requestId)
    local player = Player()
    if not player then
        print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId)
            .. " {\"error\":\"player unavailable\",\"ok\":false}")
        return
    end
    local status, prepared = player:invokeFunction(
        "omnispaceclientproof.lua", "prepareObservation",
        observationId, nonce, uiState, fiducial)
    local ok = status == 0 and prepared == true
    print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId)
        .. " {\"ok\":" .. tostring(ok)
        .. ",\"operation\":\"prepare\""
        .. (ok and "}" or ",\"error\":\"client proof unavailable\"}"))
end

function finishPlayer(reason, requestId)
    local player = Player()
    if not player then
        print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId)
            .. " {\"error\":\"player unavailable\",\"ok\":false}")
        return
    end
    pcall(function()
        player:invokeFunction(
            "omnispaceinputreceipt.lua", "enableCapture", false)
    end)
    print("OMNISPACE_CONTROL_RESPONSE " .. tostring(requestId)
        .. " {\"ok\":true,\"operation\":\"finish-player\"}")
end
]==]

function execute(sender, command, playerIndex, operation, arg1, arg2, arg3, arg4, requestId)
    if sender and tonumber(sender) and tonumber(sender) > 0 then
        return 1, "", "Omnispace commands require the dedicated server console."
    end
    if not playerIndex or not operation or not requestId then
        return 1, "", "usage: /omnispacecontrol <player> <operation> <arg1> <arg2> <arg3> <arg4> <request-id>"
    end
    local player = Player(tonumber(playerIndex))
    if not player then
        emitResult(requestId, {ok = false, error = "player or craft unavailable"})
        return 1, "", "omnispacecontrol: player or craft unavailable"
    end
    if operation == "activate" or operation == "begin-player"
        or operation == "prepare" or operation == "finish-player" then
        local fixtureId = player:getValue("omnispace.bootstrap_craft_id")
        if not fixtureId then
            emitResult(requestId, {ok = false, error = "bootstrap craft id unavailable"})
            return 1, "", "omnispacecontrol: bootstrap craft id unavailable"
        end
        local functionName = "activate"
        local factionArgs = {tostring(fixtureId), requestId}
        if operation == "begin-player" then
            functionName = "beginEpisode"
            factionArgs = {arg1, tostring(fixtureId), requestId}
        elseif operation == "prepare" then
            functionName = "prepareObservation"
            factionArgs = {arg1, arg2, arg3, arg4, requestId}
        elseif operation == "finish-player" then
            functionName = "finishPlayer"
            factionArgs = {arg1, requestId}
        end
        local status = runFactionCode(
            player.index, true, FACTION_DRIVER, functionName,
            unpack(factionArgs))
        if status ~= 0 then
            emitResult(requestId, {ok = false, error = "player faction unavailable"})
            return 1, "", "omnispacecontrol: player faction unavailable"
        end
        return 0, "omnispacecontrol " .. tostring(operation), ""
    end
    local x, y = player:getSectorCoordinates()
    if operation == "bootstrap" then
        -- Bootstrap inside the player's actual sector. Merely changing the
        -- coordinate fields does not transfer the faction's update context and
        -- would leave an apparently matching but unusable cross-sector craft.
        Galaxy():keepOrGetSector(x, y, 90)
        if not Galaxy():sectorLoaded(x, y) then
            emitResult(
                requestId,
                {ok = false, error = "bootstrap sector loading; retry"})
            return 1, "", "omnispacecontrol: bootstrap sector loading"
        end
    end
    local ok, result = pcall(function()
        return runSectorCode(
            x, y, false, DRIVER, "run", playerIndex, operation,
            arg1, arg2, arg3, arg4, requestId)
    end)
    if not ok then
        emitResult(requestId, {ok = false, error = tostring(result)})
        return 1, "", "omnispacecontrol: sector invocation failed"
    end
    return 0, "omnispacecontrol " .. tostring(operation), ""
end

function getDescription()
    return "Omnispace native-evaluation control plane."
end

function getHelp()
    return "/omnispacecontrol <player> <operation> <arg1> <arg2> <arg3> <arg4> <request-id>"
end
