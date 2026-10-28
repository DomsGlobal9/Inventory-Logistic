from src.shiprocket_app.shiprocket_errors import call_shiprocket
from src.shiprocket_app.shiprocket_products_app.services import ShiprocketProductsService, shiprocket_products_service
from src.shiprocket_app.shiprocket_products_app.schemas import CatalogQuery, InventoryResponse, Product, ProductListResponse


class ShiprocketProductsController:
    def __init__(self, service: ShiprocketProductsService = shiprocket_products_service):
        self.service = service

    async def list_products(self, query: CatalogQuery) -> ProductListResponse:
        return ProductListResponse(**await call_shiprocket(self.service.list_products(query)))

    async def get_product(self, product_id: int) -> Product:
        return Product(**await call_shiprocket(self.service.get_product(product_id)))

    async def list_inventory(self, query: CatalogQuery) -> InventoryResponse:
        return InventoryResponse(**await call_shiprocket(self.service.list_inventory(query)))


shiprocket_products_controller = ShiprocketProductsController()
