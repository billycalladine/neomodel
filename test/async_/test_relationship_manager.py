from unittest.mock import AsyncMock, MagicMock, patch
from test._async_compat import mark_async_test
import pytest
from neomodel.async_.relationship_manager import (
    AsyncRelationshipManager,
    check_source,
)
from neomodel.util import INCOMING, OUTGOING, EITHER
from neomodel.async_.relationship import AsyncStructuredRel


# Fixtures
@pytest.fixture
def mock_source_node():
    """Create a mock source node with required attributes."""
    node = MagicMock()
    node.__class__.__name__ = "TestNode"
    node.element_id = "test-element-id-123"
    node._pre_action_check = MagicMock()
    node.cypher = AsyncMock(return_value=[[[]]])
    return node


@pytest.fixture
def mock_target_node():
    """Create a mock target node."""
    node = MagicMock()
    node.__class__.__name__ = "TargetNode"
    node.element_id = "target-element-id-456"
    node.defined_properties = MagicMock(return_value={})
    return node


@pytest.fixture
def basic_definition():
    """Basic relationship definition."""
    return {
        "direction": OUTGOING,
        "relation_type": "KNOWS",
        "node_class": MagicMock,
        "model": None,
    }


@pytest.fixture
def relationship_manager(mock_source_node, basic_definition):
    """Create a basic AsyncRelationshipManager instance."""
    return AsyncRelationshipManager(mock_source_node, "friends", basic_definition)


class TestHelperFunctions:
    def test_check_source_decorator_calls_pre_action_check(self):
        """Test check_source decorator calls _pre_action_check."""
        mock_obj = MagicMock()
        mock_obj.source._pre_action_check = MagicMock()
        mock_obj.name = "test_rel"
        
        @check_source
        def dummy_function(self, arg):
            return arg
        
        result = dummy_function(mock_obj, "test_arg")
        
        mock_obj.source._pre_action_check.assert_called_once_with("test_rel.dummy_function")
        assert result == "test_arg"


class TestAsyncRelationshipManagerInit:
    def test_init_sets_attributes(self, mock_source_node, basic_definition):
        """Test __init__ correctly sets all attributes."""
        manager = AsyncRelationshipManager(mock_source_node, "friends", basic_definition)
        
        assert manager.source is mock_source_node
        assert manager.source_class == mock_source_node.__class__
        assert manager.name == "friends"
        assert manager.definition == basic_definition

    @pytest.mark.parametrize("direction,expected_str", [
        (OUTGOING, "an outgoing"),
        (INCOMING, "an incoming"),
        (EITHER, "either"),
    ])
    def test_str_representation(self, mock_source_node, direction, expected_str):
        """Test __str__ returns correct representation for different directions."""
        definition = {
            "direction": direction,
            "relation_type": "KNOWS",
            "node_class": MagicMock,
            "model": None,
        }
        manager = AsyncRelationshipManager(mock_source_node, "friends", definition)
        
        str_repr = str(manager)
        
        assert expected_str in str_repr
        assert "KNOWS" in str_repr
        assert "TestNode" in str_repr
        assert "test-element-id-123" in str_repr


class TestCheckNode:
    def test_check_node_valid(self, relationship_manager, mock_target_node):
        """Test _check_node passes with valid node."""
        relationship_manager.definition["node_class"] = mock_target_node.__class__
        
        relationship_manager._check_node(mock_target_node)

    def test_check_node_wrong_class(self, relationship_manager):
        """Test _check_node raises ValueError for wrong class."""
        wrong_node = MagicMock()
        wrong_node.__class__ = type("WrongClass", (), {})
        relationship_manager.definition["node_class"] = type("ExpectedClass", (), {})
        
        with pytest.raises(ValueError, match="Expected node of class"):
            relationship_manager._check_node(wrong_node)

    def test_check_node_unsaved(self, relationship_manager):
        """Test _check_node raises ValueError for unsaved node."""
        unsaved_node = MagicMock(spec=[])
        relationship_manager.definition["node_class"] = unsaved_node.__class__
        
        with pytest.raises(ValueError, match="Can't perform operation on unsaved node"):
            relationship_manager._check_node(unsaved_node)


@mark_async_test
class TestConnectMethod:
    async def test_connect_without_properties(
        self, relationship_manager, mock_target_node, mock_source_node
    ):
        """Test connect method without relationship properties."""
        relationship_manager.definition["node_class"] = mock_target_node.__class__
        relationship_manager._check_cardinality = AsyncMock()
        
        with patch("neomodel.async_.relationship_manager.adb") as mock_adb:
            mock_adb.get_id_method = AsyncMock(return_value="elementId")
            mock_adb.parse_element_id = AsyncMock(return_value="parsed-id")
            
            result = await relationship_manager.connect(mock_target_node)
        
        assert result is None
        relationship_manager._check_cardinality.assert_called_once()
        mock_source_node.cypher.assert_called_once()

    async def test_connect_with_properties_no_model_raises(
        self, relationship_manager, mock_target_node
    ):
        """Test connect raises NotImplementedError when properties given without model."""
        relationship_manager.definition["node_class"] = mock_target_node.__class__
        relationship_manager.definition["model"] = None
        relationship_manager._check_cardinality = AsyncMock()
        
        with pytest.raises(
            NotImplementedError,
            match="Relationship properties without using a relationship model"
        ):
            await relationship_manager.connect(mock_target_node, {"prop": "value"})

    async def test_connect_with_model_and_properties(
        self, relationship_manager, mock_target_node, mock_source_node
    ):
        """Test connect with relationship model and properties."""
        # Setup relationship model
        mock_rel_model = MagicMock(spec=AsyncStructuredRel)
        mock_rel_instance = MagicMock()
        mock_rel_instance.__properties__ = {"prop1": "value1"}
        mock_rel_model.return_value = mock_rel_instance
        mock_rel_model.deflate = MagicMock(return_value={"prop1": "value1"})
        mock_rel_model.inflate = MagicMock(return_value=mock_rel_instance)
        
        relationship_manager.definition["node_class"] = mock_target_node.__class__
        relationship_manager.definition["model"] = mock_rel_model
        relationship_manager._check_cardinality = AsyncMock()
        relationship_manager._set_start_end_cls = MagicMock(return_value=mock_rel_instance)
        
        # Mock the cypher result
        mock_source_node.cypher = AsyncMock(return_value=[[[{"prop1": "value1"}]]])
        
        with patch("neomodel.async_.relationship_manager.adb") as mock_adb:
            mock_adb.get_id_method = AsyncMock(return_value="elementId")
            mock_adb.parse_element_id = AsyncMock(return_value="parsed-id")
            
            result = await relationship_manager.connect(
                mock_target_node, {"prop1": "value1"}
            )
        
        assert result is mock_rel_instance
        relationship_manager._check_cardinality.assert_called_once()

    async def test_connect_calls_pre_save_hook(
        self, relationship_manager, mock_target_node, mock_source_node
    ):
        """Test connect calls pre_save hook if it exists."""
        mock_rel_model = MagicMock()
        mock_rel_instance = MagicMock()
        mock_rel_instance.__properties__ = {}
        mock_rel_instance.pre_save = MagicMock()
        mock_rel_model.return_value = mock_rel_instance
        mock_rel_model.deflate = MagicMock(return_value={})
        mock_rel_model.inflate = MagicMock(return_value=mock_rel_instance)
        
        relationship_manager.definition["node_class"] = mock_target_node.__class__
        relationship_manager.definition["model"] = mock_rel_model
        relationship_manager._check_cardinality = AsyncMock()
        relationship_manager._set_start_end_cls = MagicMock(return_value=mock_rel_instance)
        
        mock_source_node.cypher = AsyncMock(return_value=[[[{}]]])
        
        with patch("neomodel.async_.relationship_manager.adb") as mock_adb:
            mock_adb.get_id_method = AsyncMock(return_value="elementId")
            mock_adb.parse_element_id = AsyncMock(return_value="parsed-id")
            
            await relationship_manager.connect(mock_target_node)
        
        mock_rel_instance.pre_save.assert_called_once()

    async def test_connect_calls_post_save_hook(
        self, relationship_manager, mock_target_node, mock_source_node
    ):
        """Test connect calls post_save hook if it exists."""
        mock_rel_model = MagicMock()
        mock_rel_instance = MagicMock()
        mock_rel_instance.__properties__ = {}
        mock_rel_instance.post_save = MagicMock()
        mock_rel_model.return_value = mock_rel_instance
        mock_rel_model.deflate = MagicMock(return_value={})
        mock_rel_model.inflate = MagicMock(return_value=mock_rel_instance)
        
        relationship_manager.definition["node_class"] = mock_target_node.__class__
        relationship_manager.definition["model"] = mock_rel_model
        relationship_manager._check_cardinality = AsyncMock()
        relationship_manager._set_start_end_cls = MagicMock(return_value=mock_rel_instance)
        
        mock_source_node.cypher = AsyncMock(return_value=[[[{}]]])
        
        with patch("neomodel.async_.relationship_manager.adb") as mock_adb:
            mock_adb.get_id_method = AsyncMock(return_value="elementId")
            mock_adb.parse_element_id = AsyncMock(return_value="parsed-id")
            
            await relationship_manager.connect(mock_target_node)
        
        mock_rel_instance.post_save.assert_called_once()

    async def test_connect_checks_inverse_cardinality(
        self, relationship_manager, mock_target_node, mock_source_node
    ):
        """Test connect checks cardinality on inverse relationship."""
        # Setup inverse relationship on target node
        inverse_rel_manager = MagicMock()
        inverse_rel_manager._check_cardinality = AsyncMock()
        
        mock_target_node.defined_properties = MagicMock(return_value={
            "inverse_rel": MagicMock(
                definition={
                    "relation_type": "KNOWS",
                    "direction": INCOMING,
                    "node_class": mock_source_node.__class__,
                }
            )
        })
        mock_target_node.inverse_rel = inverse_rel_manager
        
        relationship_manager.definition["node_class"] = mock_target_node.__class__
        relationship_manager.definition["relation_type"] = "KNOWS"
        relationship_manager.definition["direction"] = OUTGOING
        relationship_manager._check_cardinality = AsyncMock()
        
        with patch("neomodel.async_.relationship_manager.adb") as mock_adb:
            mock_adb.get_id_method = AsyncMock(return_value="elementId")
            mock_adb.parse_element_id = AsyncMock(return_value="parsed-id")
            
            await relationship_manager.connect(mock_target_node)
        
        inverse_rel_manager._check_cardinality.assert_called_once()

    async def test_connect_invalid_node_raises(self, relationship_manager):
        """Test connect raises ValueError for invalid node."""
        invalid_node = MagicMock()
        invalid_node.__class__ = type("WrongClass", (), {})
        relationship_manager.definition["node_class"] = type("ExpectedClass", (), {})
        
        with pytest.raises(ValueError, match="Expected node of class"):
            await relationship_manager.connect(invalid_node)


# Tests for __await__ method
@mark_async_test
class TestAwaitMethod:
    async def test_await_calls_all(self, relationship_manager):
        """Test __await__ delegates to all() method."""
        mock_all = AsyncMock(return_value=[])
        relationship_manager.all = mock_all
        
        result = await relationship_manager
        
        assert result == []
        mock_all.assert_called_once()


# Integration-style tests
@mark_async_test
class TestRelationshipManagerIntegration:
    async def test_full_connect_workflow(self, mock_source_node):
        """Test complete connect workflow with all components."""
        # Setup nodes
        target_node = MagicMock()
        target_node.__class__.__name__ = "Person"
        target_node.element_id = "person-456"
        target_node.defined_properties = MagicMock(return_value={})
        
        # Setup definition with model
        definition = {
            "direction": OUTGOING,
            "relation_type": "FRIENDS_WITH",
            "node_class": target_node.__class__,
            "model": None,
        }
        
        manager = AsyncRelationshipManager(mock_source_node, "friends", definition)
        manager._check_cardinality = AsyncMock()
        
        with patch("neomodel.async_.relationship_manager.adb") as mock_adb:
            mock_adb.get_id_method = AsyncMock(return_value="elementId")
            mock_adb.parse_element_id = AsyncMock(return_value="parsed-id")
            
            result = await manager.connect(target_node)
        
        assert result is None
        mock_source_node._pre_action_check.assert_called()
        mock_source_node.cypher.assert_called_once()