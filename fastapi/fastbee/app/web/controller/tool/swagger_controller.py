"""com.fastbee.web.controller.tool.SwaggerController (springboot/fastbee-admin/src/main/java/com/fastbee/web/controller/tool/SwaggerController.java):
the 接口文档 page, a redirect to Swagger UI behind the tool:swagger:view permission."""

from fastbee.app.common.core.controller.base_controller import BaseController


class SwaggerController(BaseController):
    def index(self):
        return self.redirect("/swagger-ui.html")
