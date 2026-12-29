-- namespace OmnispaceCraftController
OmnispaceCraftController = {}
include("callable")

local expectedCraftId = ""
local episodeId = ""

function OmnispaceCraftController.initialize()
end

function OmnispaceCraftController.assignEpisodeCraft(id, craftId, playerIndex)
    if not onServer() then return false end
    local player = Player()
    local craft = Entity(Uuid(tostring(craftId)))
    if not player or not craft then return false end
    if craft.factionIndex ~= player.index then return false end

    episodeId = tostring(id or "")
    expectedCraftId = tostring(craft.id)
    player.craft = craft
    player:setValue("omnispace.episode_id", episodeId)
    player:setValue("omnispace.expected_craft_id", expectedCraftId)
    player:addScriptOnce("omnispaceclientproof.lua")
    player:addScriptOnce("omnispaceinputreceipt.lua")
    craft:setValue("omnispace.episode_id", episodeId)
    craft:setValue("omnispace.player_index", player.index)
    craft:setValue("omnispace.scored_craft", true)
    craft:setValue("omnispace.scenario_entity", true)
    craft:setValue("omnispace.npc_autopilot_disabled", true)
    return player.craft ~= nil and tostring(player.craft.id) == expectedCraftId
end

function OmnispaceCraftController.proof()
    local player = Player(callingPlayer)
    if not player then return {ok = false, error = "no player"} end
    local craft = player.craft
    return {
        ok = craft ~= nil and tostring(craft.id) == expectedCraftId,
        episode_id = episodeId,
        player_id = tostring(player.index),
        controlled_entity_id = craft and tostring(craft.id) or "",
        expected_entity_id = expectedCraftId,
    }
end

callable(OmnispaceCraftController, "assignEpisodeCraft")
callable(OmnispaceCraftController, "proof")
