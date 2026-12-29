-- namespace OmnispaceEpisodeController
OmnispaceEpisodeController = {}
include("callable")

local episodeId = ""
local phase = "idle"
local decisionFrozen = false
local semanticFingerprint = ""
local engineRuntime = 0
local frozenEntities = {}
local windowKind = ""
local windowTarget = 0
local windowElapsed = 0

local function taggedScenarioEntities()
    local result = {}
    local sector = Sector()
    if not sector then return result end
    for _, entity in pairs({sector:getEntities()}) do
        if entity and entity:getValue("omnispace.scenario_entity") == true then
            table.insert(result, entity)
        end
    end
    return result
end

local function releaseControls(entity)
    if not entity then return end
    local control = ControlUnit(entity)
    if control then
        pcall(function() control.autoPilotEnabled = false end)
        pcall(function() control:stopShip() end)
        pcall(function() control:stopSteering() end)
    end
    pcall(function() Velocity(entity.index).velocity = dvec3(0, 0, 0) end)
end

local function publish()
    local sector = Sector()
    sector:setValue("omnispace.episode_id", episodeId)
    sector:setValue("omnispace.phase", phase)
    sector:setValue("omnispace.decision_frozen", decisionFrozen)
    sector:setValue("omnispace.semantic_fingerprint", semanticFingerprint)
    sector:setValue("omnispace.engine_runtime", engineRuntime)
    sector:setValue("omnispace.window_kind", windowKind)
    sector:setValue("omnispace.window_target", windowTarget)
    sector:setValue("omnispace.window_elapsed", windowElapsed)
end

function OmnispaceEpisodeController.initialize()
    if onServer() then
        Sector():registerCallback("onDestroyed", "onEntityDestroyed")
        publish()
    end
end

function OmnispaceEpisodeController.getUpdateInterval()
    return 0
end

function OmnispaceEpisodeController.updateServer(timeStep)
    if phase == "idle" or phase == "finished" then return end
    if decisionFrozen then
        for _, snapshot in pairs(frozenEntities) do
            local entity = Entity(snapshot.index)
            if entity then
                pcall(function() entity.invincible = true end)
                releaseControls(entity)
            end
        end
    else
        local consumed = timeStep
        if windowTarget > 0 then
            consumed = math.min(timeStep, math.max(0, windowTarget - windowElapsed))
        end
        engineRuntime = engineRuntime + consumed
        windowElapsed = windowElapsed + consumed
        if windowTarget > 0 and windowElapsed >= windowTarget then
            OmnispaceEpisodeController.setDecisionFrozen(true)
            phase = windowKind == "settle" and "settled" or "decision"
        end
    end
    publish()
end

function OmnispaceEpisodeController.beginEpisode(id, fingerprint)
    if not onServer() then return false end
    if phase == "running" then return false end
    episodeId = tostring(id or "")
    semanticFingerprint = tostring(fingerprint or "")
    engineRuntime = 0
    phase = "running"
    decisionFrozen = false
    frozenEntities = {}
    windowKind = ""
    windowTarget = 0
    windowElapsed = 0
    publish()
    OmnispaceEpisodeController.setDecisionFrozen(true)
    return episodeId ~= ""
end

function OmnispaceEpisodeController.setDecisionFrozen(frozen)
    if not onServer() or phase == "idle" or phase == "finished" then return false end
    local requested = frozen == true
    if requested == decisionFrozen then return true end
    decisionFrozen = requested
    if decisionFrozen then
        frozenEntities = {}
        for _, entity in pairs(taggedScenarioEntities()) do
            releaseControls(entity)
            frozenEntities[#frozenEntities + 1] = {
                index = entity.index,
                transform = entity.position,
                velocity = Velocity(entity.index) and Velocity(entity.index).velocity or vec3(),
                invincible = entity.invincible == true,
            }
            entity.invincible = true
        end
    else
        for _, snapshot in pairs(frozenEntities) do
            local entity = Entity(snapshot.index)
            if entity then entity.invincible = snapshot.invincible end
        end
        frozenEntities = {}
    end
    publish()
    return true
end

function OmnispaceEpisodeController.beginWindow(kind, seconds)
    if not onServer() or phase == "finished" then return false end
    windowKind = tostring(kind or "")
    windowTarget = math.max(0, tonumber(seconds) or 0)
    windowElapsed = 0
    OmnispaceEpisodeController.setDecisionFrozen(false)
    phase = windowKind
    publish()
    return windowTarget > 0
end

function OmnispaceEpisodeController.finishEpisode(reason)
    if not onServer() then return false end
    OmnispaceEpisodeController.setDecisionFrozen(false)
    phase = "finished"
    Sector():setValue("omnispace.termination_reason", tostring(reason or ""))
    publish()
    return true
end

function OmnispaceEpisodeController.proof()
    return {
        episode_id = episodeId,
        phase = phase,
        decision_frozen = decisionFrozen,
        semantic_fingerprint = semanticFingerprint,
        engine_runtime = engineRuntime,
    }
end

function OmnispaceEpisodeController.onEntityDestroyed(index)
    Sector():setValue("omnispace.last_destroyed_entity", tostring(index))
end

callable(OmnispaceEpisodeController, "beginEpisode")
callable(OmnispaceEpisodeController, "setDecisionFrozen")
callable(OmnispaceEpisodeController, "beginWindow")
callable(OmnispaceEpisodeController, "finishEpisode")
callable(OmnispaceEpisodeController, "proof")
